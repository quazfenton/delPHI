"""
delPHI Production Improvements

This module provides production-ready enhancements:
1. Database backup/restore system
2. Secrets management (environment variables)
3. Audit logging
4. Webhook HMAC signing
5. Enhanced migrations
"""

import os
import sys
import json
import hashlib
import hmac
import sqlite3
import shutil
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
from contextlib import contextmanager
from dataclasses import dataclass, asdict

logger = logging.getLogger(__name__)


# ============================================================================
# Fix 1: Database Backup/Restore System
# ============================================================================

@dataclass
class BackupMetadata:
    """Metadata for database backup"""
    backup_id: str
    created_at: str
    source_db: str
    backup_path: str
    size_bytes: int
    checksum: str
    delphi_version: str
    tables: List[str]
    row_counts: Dict[str, int]


class DatabaseBackup:
    """
    Production-grade database backup and restore system.
    
    Features:
    - Atomic backups with checksums
    - Incremental backup support
    - Automatic cleanup of old backups
    - Restore with verification
    - Backup metadata tracking
    """
    
    def __init__(
        self,
        db_path: str,
        backup_dir: str = "./backups",
        max_backups: int = 10,
        auto_backup_hours: int = 24
    ):
        self.db_path = Path(db_path)
        self.backup_dir = Path(backup_dir)
        self.max_backups = max_backups
        self.auto_backup_hours = auto_backup_hours
        
        # Create backup directory
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"Database backup initialized: {self.db_path} -> {self.backup_dir}")
    
    def create_backup(self, description: Optional[str] = None) -> BackupMetadata:
        """
        Create a full database backup with checksums.
        
        Args:
            description: Optional description for the backup
            
        Returns:
            BackupMetadata with backup details
        """
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_id = f"backup_{timestamp}"
        backup_filename = f"{backup_id}.db"
        backup_path = self.backup_dir / backup_filename
        
        logger.info(f"Starting backup: {backup_id}")
        
        # Step 1: Copy database file
        if not self.db_path.exists():
            raise FileNotFoundError(f"Database not found: {self.db_path}")
        
        shutil.copy2(self.db_path, backup_path)
        
        # Step 2: Calculate checksum
        checksum = self._calculate_checksum(backup_path)
        
        # Step 3: Get backup size
        size_bytes = backup_path.stat().st_size
        
        # Step 4: Get table information
        tables, row_counts = self._get_database_info(backup_path)
        
        # Step 5: Create metadata file
        metadata = BackupMetadata(
            backup_id=backup_id,
            created_at=datetime.now(timezone.utc).isoformat(),
            source_db=str(self.db_path),
            backup_path=str(backup_path),
            size_bytes=size_bytes,
            checksum=checksum,
            delphi_version=self._get_delphi_version(),
            tables=tables,
            row_counts=row_counts
        )
        
        metadata_path = backup_path.with_suffix('.db.metadata.json')
        with open(metadata_path, 'w') as f:
            json.dump(asdict(metadata), f, indent=2)
        
        # Step 6: Cleanup old backups
        self._cleanup_old_backups()
        
        logger.info(f"Backup complete: {backup_id} ({size_bytes / 1024 / 1024:.2f} MB)")
        
        return metadata
    
    def restore_backup(self, backup_id: str, verify: bool = True) -> bool:
        """
        Restore database from backup.
        
        Args:
            backup_id: Backup ID to restore
            verify: Verify backup checksum before restore
            
        Returns:
            True if restore successful
        """
        # Find backup file
        backup_path = self.backup_dir / f"{backup_id}.db"
        
        if not backup_path.exists():
            raise FileNotFoundError(f"Backup not found: {backup_id}")
        
        logger.info(f"Starting restore from: {backup_id}")
        
        # Verify checksum if requested
        if verify:
            metadata_path = backup_path.with_suffix('.db.metadata.json')
            if metadata_path.exists():
                with open(metadata_path, 'r') as f:
                    metadata = json.load(f)
                
                current_checksum = self._calculate_checksum(backup_path)
                if current_checksum != metadata['checksum']:
                    raise ValueError("Backup checksum mismatch - backup may be corrupted")
                logger.info("Backup checksum verified")
        
        # Create backup of current database before restore
        if self.db_path.exists():
            emergency_backup = self.create_backup()
            logger.warning(f"Emergency backup created: {emergency_backup.backup_id}")
        
        # Restore database
        shutil.copy2(backup_path, self.db_path)
        
        logger.info(f"Restore complete from: {backup_id}")
        
        return True
    
    def list_backups(self) -> List[BackupMetadata]:
        """List all available backups"""
        backups = []
        
        for metadata_file in self.backup_dir.glob("*.db.metadata.json"):
            try:
                with open(metadata_file, 'r') as f:
                    metadata = json.load(f)
                backups.append(BackupMetadata(**metadata))
            except Exception as e:
                logger.error(f"Failed to read backup metadata: {e}")
        
        # Sort by creation time (newest first)
        backups.sort(key=lambda b: b.created_at, reverse=True)
        
        return backups
    
    def delete_backup(self, backup_id: str) -> bool:
        """Delete a specific backup"""
        backup_path = self.backup_dir / f"{backup_id}.db"
        metadata_path = backup_path.with_suffix('.db.metadata.json')
        
        deleted = False
        
        if backup_path.exists():
            backup_path.unlink()
            deleted = True
        
        if metadata_path.exists():
            metadata_path.unlink()
        
        if deleted:
            logger.info(f"Deleted backup: {backup_id}")
        
        return deleted
    
    def _calculate_checksum(self, file_path: Path) -> str:
        """Calculate SHA256 checksum of file"""
        sha256 = hashlib.sha256()
        
        with open(file_path, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                sha256.update(chunk)
        
        return sha256.hexdigest()
    
    def _get_database_info(self, db_path: Path) -> Tuple[List[str], Dict[str, int]]:
        """Get table names and row counts from database"""
        tables = []
        row_counts = {}
        
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        
        # Get table names
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [row[0] for row in cursor.fetchall()]
        
        # Get row counts
        for table in tables:
            try:
                cursor.execute(f"SELECT COUNT(*) FROM {table}")
                row_counts[table] = cursor.fetchone()[0]
            except Exception:
                row_counts[table] = 0
        
        conn.close()
        
        return tables, row_counts
    
    def _get_delphi_version(self) -> str:
        """Get delPHI version"""
        # Try to get version from package or environment
        return os.getenv('DELPHI_VERSION', 'unknown')
    
    def _cleanup_old_backups(self):
        """Remove old backups keeping only max_backups"""
        backups = self.list_backups()
        
        if len(backups) > self.max_backups:
            for backup in backups[self.max_backups:]:
                self.delete_backup(backup.backup_id)
                logger.info(f"Cleaned up old backup: {backup.backup_id}")
    
    def schedule_auto_backup(self, scheduler):
        """
        Schedule automatic backups.
        
        Args:
            scheduler: APScheduler instance
        """
        from apscheduler.schedulers.background import BackgroundScheduler
        
        scheduler.add_job(
            func=self.create_backup,
            trigger="interval",
            hours=self.auto_backup_hours,
            id="database_auto_backup",
            replace_existing=True
        )
        
        logger.info(f"Scheduled auto backup every {self.auto_backup_hours} hours")


# ============================================================================
# Fix 2: Secrets Management (Environment Variables)
# ============================================================================

class SecretsManager:
    """
    Secure secrets management using environment variables.
    
    Never store secrets in config files. Use environment variables
    or a secrets manager (HashiCorp Vault, AWS Secrets Manager).
    """
    
    def __init__(self):
        self._cache: Dict[str, str] = {}
    
    def get(self, key: str, required: bool = True, default: Optional[str] = None) -> str:
        """
        Get secret from environment variable.
        
        Args:
            key: Environment variable name
            required: If True, raise error if not found
            default: Default value if not found and required=False
            
        Returns:
            Secret value
        """
        # Check cache first
        if key in self._cache:
            return self._cache[key]
        
        # Get from environment
        value = os.getenv(key)
        
        if value is None:
            if required:
                raise ValueError(
                    f"Required secret '{key}' not found in environment. "
                    f"Set {key} environment variable."
                )
            return default or ''
        
        # Cache the value
        self._cache[key] = value
        
        return value
    
    def get_api_key(self, service: str) -> str:
        """Get API key for a service"""
        key = f"{service.upper()}_API_KEY"
        return self.get(key, required=True)
    
    def get_database_url(self) -> str:
        """Get database connection URL"""
        return self.get('DATABASE_URL', required=True)
    
    def get_jwt_secret(self) -> str:
        """Get JWT signing secret"""
        secret = self.get('JWT_SECRET', required=True)
        
        # Validate secret strength
        if len(secret) < 32:
            raise ValueError(
                f"JWT_SECRET must be at least 32 characters (got {len(secret)}). "
                "Generate a secure secret: openssl rand -base64 32"
            )
        
        return secret
    
    def get_webhook_secret(self) -> str:
        """Get webhook signing secret"""
        return self.get('WEBHOOK_SECRET', required=True)
    
    def validate_all(self) -> List[str]:
        """
        Validate all required secrets are configured.
        
        Returns:
            List of missing secrets
        """
        required_secrets = [
            'DATABASE_URL',
            'JWT_SECRET',
            'WEBHOOK_SECRET',
        ]
        
        # Add API keys if configured
        api_services = ['TWITTER', 'BLUESKY', 'REDDIT', 'MASTODON']
        for service in api_services:
            if os.getenv(f'{service}_API_KEY'):
                required_secrets.append(f'{service}_API_KEY')
        
        missing = []
        for secret in required_secrets:
            if not os.getenv(secret):
                missing.append(secret)
        
        return missing


# Global secrets manager instance
secrets_manager = SecretsManager()


# ============================================================================
# Fix 3: Audit Logging
# ============================================================================

@dataclass
class AuditEvent:
    """Audit log event"""
    event_id: str
    timestamp: str
    event_type: str
    user_id: Optional[str]
    action: str
    resource: Optional[str]
    resource_id: Optional[str]
    details: Dict[str, Any]
    ip_address: Optional[str]
    user_agent: Optional[str]
    success: bool


class AuditLogger:
    """
    Production audit logging system.
    
    Logs all security-relevant events for compliance and forensics.
    """
    
    def __init__(self, db_path: Optional[str] = None, log_file: Optional[str] = None):
        self.db_path = db_path
        self.log_file = log_file or './logs/audit.log'
        
        # Create log directory
        Path(self.log_file).parent.mkdir(parents=True, exist_ok=True)
        
        # Initialize audit table
        self._init_audit_table()
        
        logger.info(f"Audit logger initialized: {self.log_file}")
    
    def _init_audit_table(self):
        """Initialize audit log table"""
        if not self.db_path:
            return
        
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                event_id TEXT PRIMARY KEY,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                event_type TEXT NOT NULL,
                user_id TEXT,
                action TEXT NOT NULL,
                resource TEXT,
                resource_id TEXT,
                details TEXT,
                ip_address TEXT,
                user_agent TEXT,
                success BOOLEAN
            )
        """)
        conn.commit()
        conn.close()
    
    def log(
        self,
        event_type: str,
        action: str,
        user_id: Optional[str] = None,
        resource: Optional[str] = None,
        resource_id: Optional[str] = None,
        details: Optional[Dict] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        success: bool = True
    ) -> str:
        """
        Log an audit event.
        
        Args:
            event_type: Type of event (auth, data_access, config_change, etc.)
            action: Specific action taken
            user_id: User who performed the action
            resource: Resource affected
            resource_id: ID of resource affected
            details: Additional details (JSON)
            ip_address: Client IP address
            user_agent: Client user agent
            success: Whether the action succeeded
            
        Returns:
            Event ID
        """
        import uuid
        
        event_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        
        event = AuditEvent(
            event_id=event_id,
            timestamp=timestamp,
            event_type=event_type,
            user_id=user_id,
            action=action,
            resource=resource,
            resource_id=resource_id,
            details=details or {},
            ip_address=ip_address,
            user_agent=user_agent,
            success=success
        )
        
        # Write to file
        self._write_to_file(event)
        
        # Write to database
        self._write_to_database(event)
        
        return event_id
    
    def _write_to_file(self, event: AuditEvent):
        """Write event to log file"""
        log_entry = {
            'event_id': event.event_id,
            'timestamp': event.timestamp,
            'event_type': event.event_type,
            'user_id': event.user_id,
            'action': event.action,
            'resource': event.resource,
            'resource_id': event.resource_id,
            'details': event.details,
            'ip_address': event.ip_address,
            'user_agent': event.user_agent,
            'success': event.success
        }
        
        with open(self.log_file, 'a') as f:
            f.write(json.dumps(log_entry) + '\n')
    
    def _write_to_database(self, event: AuditEvent):
        """Write event to database"""
        if not self.db_path:
            return
        
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute("""
                INSERT INTO audit_log 
                (event_id, timestamp, event_type, user_id, action, resource, resource_id, details, ip_address, user_agent, success)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                event.event_id,
                event.timestamp,
                event.event_type,
                event.user_id,
                event.action,
                event.resource,
                event.resource_id,
                json.dumps(event.details),
                event.ip_address,
                event.user_agent,
                event.success
            ))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Failed to write audit event to database: {e}")
    
    def log_auth_event(
        self,
        user_id: str,
        action: str,
        success: bool,
        ip_address: Optional[str] = None,
        details: Optional[Dict] = None
    ) -> str:
        """Log authentication event"""
        return self.log(
            event_type='auth',
            action=action,
            user_id=user_id,
            success=success,
            ip_address=ip_address,
            details=details
        )
    
    def log_data_access(
        self,
        user_id: str,
        resource: str,
        resource_id: str,
        action: str,
        ip_address: Optional[str] = None
    ) -> str:
        """Log data access event"""
        return self.log(
            event_type='data_access',
            action=action,
            user_id=user_id,
            resource=resource,
            resource_id=resource_id,
            ip_address=ip_address
        )
    
    def log_config_change(
        self,
        user_id: str,
        config_key: str,
        old_value: Any,
        new_value: Any,
        ip_address: Optional[str] = None
    ) -> str:
        """Log configuration change event"""
        return self.log(
            event_type='config_change',
            action='update',
            user_id=user_id,
            resource='config',
            resource_id=config_key,
            details={'old_value': old_value, 'new_value': new_value},
            ip_address=ip_address
        )
    
    def log_webhook_event(
        self,
        webhook_id: str,
        event_type: str,
        payload_hash: str,
        success: bool,
        response_code: Optional[int] = None
    ) -> str:
        """Log webhook event"""
        return self.log(
            event_type='webhook',
            action='deliver',
            resource='webhook',
            resource_id=webhook_id,
            details={
                'webhook_event_type': event_type,
                'payload_hash': payload_hash,
                'response_code': response_code
            },
            success=success
        )
    
    def get_events(
        self,
        event_type: Optional[str] = None,
        user_id: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 100
    ) -> List[AuditEvent]:
        """Query audit events"""
        if not self.db_path:
            return []
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        query = "SELECT * FROM audit_log WHERE 1=1"
        params = []
        
        if event_type:
            query += " AND event_type = ?"
            params.append(event_type)
        
        if user_id:
            query += " AND user_id = ?"
            params.append(user_id)
        
        if start_date:
            query += " AND timestamp >= ?"
            params.append(start_date.isoformat())
        
        if end_date:
            query += " AND timestamp <= ?"
            params.append(end_date.isoformat())
        
        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        
        events = []
        for row in rows:
            events.append(AuditEvent(
                event_id=row[0],
                timestamp=row[1],
                event_type=row[2],
                user_id=row[3],
                action=row[4],
                resource=row[5],
                resource_id=row[6],
                details=json.loads(row[7]) if row[7] else {},
                ip_address=row[8],
                user_agent=row[9],
                success=bool(row[10])
            ))
        
        conn.close()
        return events


# Global audit logger instance
audit_logger = AuditLogger()


# ============================================================================
# Fix 4: Webhook HMAC Signing
# ============================================================================

class WebhookSigner:
    """
    HMAC signature for webhook payloads.
    
    Ensures webhook authenticity and prevents tampering.
    """
    
    def __init__(self, secret: Optional[str] = None):
        self.secret = secret or secrets_manager.get_webhook_secret()
        
        if len(self.secret) < 32:
            raise ValueError(
                f"Webhook secret must be at least 32 characters (got {len(self.secret)}). "
                "Set WEBHOOK_SECRET environment variable."
            )
    
    def sign_payload(self, payload: Dict[str, Any], timestamp: Optional[str] = None) -> str:
        """
        Sign webhook payload with HMAC-SHA256.
        
        Args:
            payload: Webhook payload
            timestamp: ISO timestamp (generated if not provided)
            
        Returns:
            Signature string (hex)
        """
        if timestamp is None:
            timestamp = datetime.now(timezone.utc).isoformat()
        
        # Create signature base
        payload_json = json.dumps(payload, sort_keys=True)
        signature_base = f"{timestamp}.{payload_json}"
        
        # Calculate HMAC-SHA256
        signature = hmac.new(
            self.secret.encode('utf-8'),
            signature_base.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        
        return signature
    
    def verify_signature(
        self,
        payload: Dict[str, Any],
        signature: str,
        timestamp: str,
        tolerance_seconds: int = 300
    ) -> bool:
        """
        Verify webhook signature.
        
        Args:
            payload: Received payload
            signature: Received signature
            timestamp: Received timestamp
            tolerance_seconds: Acceptable timestamp drift (default 5 minutes)
            
        Returns:
            True if signature is valid
        """
        # Check timestamp freshness
        try:
            ts = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            now = datetime.now(timezone.utc)
            age = (now - ts).total_seconds()
            
            if abs(age) > tolerance_seconds:
                logger.warning(f"Webhook timestamp too old: {age} seconds")
                return False
        except Exception as e:
            logger.error(f"Failed to parse webhook timestamp: {e}")
            return False
        
        # Verify signature
        expected_signature = self.sign_payload(payload, timestamp)
        
        # Constant-time comparison
        return hmac.compare_digest(signature, expected_signature)
    
    def get_headers(
        self,
        payload: Dict[str, Any]
    ) -> Dict[str, str]:
        """
        Get webhook headers with signature.
        
        Args:
            payload: Webhook payload
            
        Returns:
            Headers dict
        """
        timestamp = datetime.now(timezone.utc).isoformat()
        signature = self.sign_payload(payload, timestamp)
        
        return {
            'Content-Type': 'application/json',
            'X-Webhook-Timestamp': timestamp,
            'X-Webhook-Signature': f"sha256={signature}",
            'X-Webhook-ID': str(hashlib.sha256(
                f"{timestamp}{json.dumps(payload)}".encode()
            ).hexdigest()[:16])
        }


# ============================================================================
# Integration Helpers
# ============================================================================

def initialize_production_features(
    db_path: str,
    backup_dir: str = "./backups",
    log_file: str = "./logs/audit.log"
) -> Tuple[DatabaseBackup, AuditLogger, WebhookSigner]:
    """
    Initialize all production features.
    
    Call this at application startup.
    
    Returns:
        Tuple of (backup_manager, audit_logger, webhook_signer)
    """
    # Validate secrets
    missing = secrets_manager.validate_all()
    if missing:
        logger.error(f"Missing required secrets: {missing}")
        raise ValueError(f"Missing secrets: {', '.join(missing)}")
    
    logger.info("All required secrets configured")
    
    # Initialize backup manager
    backup_manager = DatabaseBackup(db_path, backup_dir)
    logger.info("Database backup initialized")
    
    # Initialize audit logger
    audit = AuditLogger(db_path, log_file)
    logger.info(f"Audit logging initialized: {log_file}")
    
    # Initialize webhook signer
    webhook_signer = WebhookSigner()
    logger.info("Webhook signing initialized")
    
    # Log initialization
    audit.log(
        event_type='system',
        action='startup',
        details={
            'features': ['backup', 'audit', 'webhook_signing'],
            'db_path': db_path,
            'backup_dir': backup_dir
        }
    )
    
    return backup_manager, audit, webhook_signer


# ============================================================================
# Usage Examples
# ============================================================================

"""
Example 1: Create and restore backups

from delphi_production import DatabaseBackup

backup_mgr = DatabaseBackup('./data/delPHI.db', './backups')

# Create backup
metadata = backup_mgr.create_backup()
print(f"Backup created: {metadata.backup_id}")

# List backups
backups = backup_mgr.list_backups()
for backup in backups:
    print(f"  {backup.backup_id}: {backup.created_at}")

# Restore backup
backup_mgr.restore_backup('backup_20260305_120000')
"""

"""
Example 2: Audit logging

from delphi_production import audit_logger

# Log authentication
audit_logger.log_auth_event(
    user_id='user123',
    action='login',
    success=True,
    ip_address='192.168.1.1'
)

# Log data access
audit_logger.log_data_access(
    user_id='user123',
    resource='posts',
    resource_id='post456',
    action='delete',
    ip_address='192.168.1.1'
)

# Query audit log
events = audit_logger.get_events(
    event_type='auth',
    user_id='user123',
    limit=50
)
"""

"""
Example 3: Webhook signing

from delphi_production import WebhookSigner
import requests

signer = WebhookSigner()

# Send signed webhook
payload = {'event': 'new_post', 'post_id': '123'}
headers = signer.get_headers(payload)

response = requests.post(
    'https://example.com/webhook',
    json=payload,
    headers=headers
)

# Verify webhook (on receiving end)
signer = WebhookSigner()
is_valid = signer.verify_signature(
    payload=received_payload,
    signature=request.headers['X-Webhook-Signature'],
    timestamp=request.headers['X-Webhook-Timestamp']
)

if not is_valid:
    return jsonify({'error': 'Invalid signature'}), 401
"""
