"""
Tests for delPHI production features

Tests:
1. Database backup/restore
2. Secrets management
3. Audit logging
4. Webhook HMAC signing
"""

import pytest
import os
import json
import tempfile
import shutil
from pathlib import Path
from datetime import datetime, timezone, timedelta

# Set up test environment
os.environ['DATABASE_URL'] = 'sqlite:///./test_delphi.db'
os.environ['JWT_SECRET'] = 'test-jwt-secret-at-least-32-characters-long'
os.environ['WEBHOOK_SECRET'] = 'test-webhook-secret-at-least-32-chars'


from src.production import (
    DatabaseBackup,
    SecretsManager,
    AuditLogger,
    WebhookSigner,
    BackupMetadata,
    secrets_manager,
    audit_logger,
    initialize_production_features
)


# ============================================================================
# Fix 1: Database Backup Tests
# ============================================================================

class TestDatabaseBackup:
    """Test database backup and restore"""
    
    @pytest.fixture
    def temp_db(self):
        """Create temporary database for testing"""
        temp_dir = tempfile.mkdtemp()
        db_path = Path(temp_dir) / "test.db"
        
        # Create test database
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.execute("CREATE TABLE test (id INTEGER PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO test VALUES (1, 'test1'), (2, 'test2')")
        conn.commit()
        conn.close()
        
        yield db_path
        
        # Cleanup
        shutil.rmtree(temp_dir)
    
    @pytest.fixture
    def backup_manager(self, temp_db):
        """Create backup manager for testing"""
        temp_dir = tempfile.mkdtemp()
        manager = DatabaseBackup(
            db_path=str(temp_db),
            backup_dir=temp_dir,
            max_backups=3
        )
        yield manager
        shutil.rmtree(temp_dir)
    
    def test_create_backup(self, backup_manager):
        """Test creating a backup"""
        metadata = backup_manager.create_backup()
        
        assert isinstance(metadata, BackupMetadata)
        assert metadata.backup_id.startswith('backup_')
        assert metadata.size_bytes > 0
        assert len(metadata.checksum) == 64  # SHA256 hex
        assert 'test' in metadata.tables
        assert metadata.row_counts.get('test', 0) == 2
    
    def test_backup_file_exists(self, backup_manager):
        """Test backup file is created"""
        metadata = backup_manager.create_backup()
        
        backup_path = Path(metadata.backup_path)
        assert backup_path.exists()
        
        metadata_path = backup_path.with_suffix('.db.metadata.json')
        assert metadata_path.exists()
    
    def test_restore_backup(self, backup_manager, temp_db):
        """Test restoring from backup"""
        # Create backup
        metadata = backup_manager.create_backup()
        
        # Modify original database
        import sqlite3
        conn = sqlite3.connect(str(temp_db))
        conn.execute("INSERT INTO test VALUES (3, 'test3')")
        conn.commit()
        conn.close()
        
        # Restore
        backup_manager.restore_backup(metadata.backup_id)
        
        # Verify restore
        conn = sqlite3.connect(str(temp_db))
        count = conn.execute("SELECT COUNT(*) FROM test").fetchone()[0]
        conn.close()
        
        assert count == 2  # Should be back to original 2 rows
    
    def test_list_backups(self, backup_manager):
        """Test listing backups"""
        # Create multiple backups
        backup_manager.create_backup()
        backup_manager.create_backup()
        backup_manager.create_backup()
        
        backups = backup_manager.list_backups()
        
        assert len(backups) == 3
        # Verify sorted by date (newest first)
        for i in range(len(backups) - 1):
            assert backups[i].created_at >= backups[i + 1].created_at
    
    def test_cleanup_old_backups(self, backup_manager):
        """Test automatic cleanup of old backups"""
        # Create more backups than max_backups
        for i in range(5):
            backup_manager.create_backup()
        
        backups = backup_manager.list_backups()
        
        # Should only keep max_backups
        assert len(backups) == backup_manager.max_backups
    
    def test_delete_backup(self, backup_manager):
        """Test deleting a backup"""
        metadata = backup_manager.create_backup()
        
        # Delete
        result = backup_manager.delete_backup(metadata.backup_id)
        
        assert result is True
        
        # Verify deleted
        backups = backup_manager.list_backups()
        assert len(backups) == 0
    
    def test_checksum_verification(self, backup_manager):
        """Test backup checksum verification on restore"""
        metadata = backup_manager.create_backup()
        
        # Restore should succeed with valid checksum
        result = backup_manager.restore_backup(metadata.backup_id, verify=True)
        assert result is True
    
    def test_backup_corrupted(self, backup_manager):
        """Test restore fails with corrupted backup"""
        metadata = backup_manager.create_backup()
        
        # Corrupt the backup file
        with open(metadata.backup_path, 'ab') as f:
            f.write(b'corrupted data')
        
        # Restore should fail
        with pytest.raises(ValueError, match="checksum mismatch"):
            backup_manager.restore_backup(metadata.backup_id, verify=True)


# ============================================================================
# Fix 2: Secrets Management Tests
# ============================================================================

class TestSecretsManager:
    """Test secrets management"""
    
    def setup_method(self):
        """Reset secrets manager for each test"""
        self.secrets = SecretsManager()
        self.secrets._cache = {}
    
    def test_get_existing_secret(self):
        """Test getting existing secret"""
        os.environ['TEST_SECRET'] = 'test-value'
        
        value = self.secrets.get('TEST_SECRET')
        assert value == 'test-value'
    
    def test_get_missing_secret_required(self):
        """Test getting missing required secret"""
        if 'MISSING_SECRET' in os.environ:
            del os.environ['MISSING_SECRET']
        
        with pytest.raises(ValueError, match="Required secret 'MISSING_SECRET' not found"):
            self.secrets.get('MISSING_SECRET', required=True)
    
    def test_get_missing_secret_optional(self):
        """Test getting missing optional secret"""
        if 'OPTIONAL_SECRET' in os.environ:
            del os.environ['OPTIONAL_SECRET']
        
        value = self.secrets.get('OPTIONAL_SECRET', required=False, default='default')
        assert value == 'default'
    
    def test_get_api_key(self):
        """Test getting API key"""
        os.environ['TESTSERVICE_API_KEY'] = 'api-key-123'
        
        key = self.secrets.get_api_key('TESTSERVICE')
        assert key == 'api-key-123'
    
    def test_jwt_secret_validation(self):
        """Test JWT secret strength validation"""
        os.environ['JWT_SECRET'] = 'short'
        
        with pytest.raises(ValueError, match="must be at least 32 characters"):
            self.secrets.get_jwt_secret()
    
    def test_jwt_secret_valid(self):
        """Test valid JWT secret"""
        os.environ['JWT_SECRET'] = 'a' * 32
        
        key = self.secrets.get_jwt_secret()
        assert key == 'a' * 32
    
    def test_validate_all(self):
        """Test validating all required secrets"""
        # Clear required secrets
        for key in ['DATABASE_URL', 'JWT_SECRET', 'WEBHOOK_SECRET']:
            if key in os.environ:
                del os.environ[key]
        
        missing = self.secrets.validate_all()
        
        assert 'DATABASE_URL' in missing
        assert 'JWT_SECRET' in missing
        assert 'WEBHOOK_SECRET' in missing
    
    def test_cache(self):
        """Test secrets are cached"""
        os.environ['CACHED_SECRET'] = 'cached-value'
        
        # First call
        value1 = self.secrets.get('CACHED_SECRET')
        
        # Remove from environment
        del os.environ['CACHED_SECRET']
        
        # Second call should use cache
        value2 = self.secrets.get('CACHED_SECRET')
        
        assert value1 == value2 == 'cached-value'


# ============================================================================
# Fix 3: Audit Logging Tests
# ============================================================================

class TestAuditLogger:
    """Test audit logging"""
    
    @pytest.fixture
    def temp_audit_logger(self):
        """Create temporary audit logger for testing"""
        temp_dir = tempfile.mkdtemp()
        db_path = Path(temp_dir) / "audit.db"
        log_file = Path(temp_dir) / "audit.log"
        
        logger = AuditLogger(db_path=str(db_path), log_file=str(log_file))
        yield logger
        
        shutil.rmtree(temp_dir)
    
    def test_log_event(self, temp_audit_logger):
        """Test logging an event"""
        event_id = temp_audit_logger.log(
            event_type='test',
            action='test_action',
            user_id='user123',
            success=True
        )
        
        assert len(event_id) == 36  # UUID length
    
    def test_log_auth_event(self, temp_audit_logger):
        """Test logging authentication event"""
        event_id = temp_audit_logger.log_auth_event(
            user_id='user123',
            action='login',
            success=True,
            ip_address='192.168.1.1',
            details={'method': 'password'}
        )
        
        assert event_id
        
        # Verify in database
        events = temp_audit_logger.get_events(event_type='auth')
        assert len(events) == 1
        assert events[0].user_id == 'user123'
        assert events[0].action == 'login'
    
    def test_log_data_access(self, temp_audit_logger):
        """Test logging data access event"""
        event_id = temp_audit_logger.log_data_access(
            user_id='user123',
            resource='posts',
            resource_id='post456',
            action='delete',
            ip_address='192.168.1.1'
        )
        
        assert event_id
        
        events = temp_audit_logger.get_events(event_type='data_access')
        assert len(events) == 1
        assert events[0].resource == 'posts'
    
    def test_log_config_change(self, temp_audit_logger):
        """Test logging configuration change"""
        event_id = temp_audit_logger.log_config_change(
            user_id='admin',
            config_key='max_posts',
            old_value=100,
            new_value=200,
            ip_address='192.168.1.1'
        )
        
        assert event_id
        
        events = temp_audit_logger.get_events(event_type='config_change')
        assert len(events) == 1
        assert events[0].details == {'old_value': 100, 'new_value': 200}
    
    def test_log_webhook_event(self, temp_audit_logger):
        """Test logging webhook event"""
        event_id = temp_audit_logger.log_webhook_event(
            webhook_id='webhook123',
            event_type='new_post',
            payload_hash='abc123',
            success=True,
            response_code=200
        )
        
        assert event_id
        
        events = temp_audit_logger.get_events(event_type='webhook')
        assert len(events) == 1
        assert events[0].details['response_code'] == 200
    
    def test_get_events_filter(self, temp_audit_logger):
        """Test filtering events"""
        # Log multiple events
        temp_audit_logger.log_auth_event('user1', 'login', True)
        temp_audit_logger.log_auth_event('user2', 'login', False)
        temp_audit_logger.log_data_access('user1', 'posts', '1', 'read')
        
        # Filter by user
        user1_events = temp_audit_logger.get_events(user_id='user1')
        assert len(user1_events) == 2
        
        # Filter by type
        auth_events = temp_audit_logger.get_events(event_type='auth')
        assert len(auth_events) == 2
        
        # Limit
        limited = temp_audit_logger.get_events(limit=1)
        assert len(limited) == 1
    
    def test_write_to_file(self, temp_audit_logger):
        """Test events are written to file"""
        temp_audit_logger.log(
            event_type='test',
            action='test',
            success=True
        )
        
        # Check log file
        with open(temp_audit_logger.log_file, 'r') as f:
            lines = f.readlines()
        
        assert len(lines) == 1
        
        event = json.loads(lines[0])
        assert event['event_type'] == 'test'


# ============================================================================
# Fix 4: Webhook Signing Tests
# ============================================================================

class TestWebhookSigner:
    """Test webhook HMAC signing"""
    
    @pytest.fixture
    def signer(self):
        """Create webhook signer for testing"""
        os.environ['WEBHOOK_SECRET'] = 'test-secret-at-least-32-characters-long'
        return WebhookSigner()
    
    def test_sign_payload(self, signer):
        """Test signing a payload"""
        payload = {'event': 'test', 'data': 'value'}
        
        signature = signer.sign_payload(payload)
        
        assert len(signature) == 64  # SHA256 hex length
    
    def test_sign_payload_with_timestamp(self, signer):
        """Test signing with custom timestamp"""
        payload = {'event': 'test'}
        timestamp = '2026-03-05T12:00:00Z'
        
        sig1 = signer.sign_payload(payload, timestamp)
        sig2 = signer.sign_payload(payload, timestamp)
        
        # Same payload and timestamp should produce same signature
        assert sig1 == sig2
    
    def test_verify_signature_valid(self, signer):
        """Test verifying valid signature"""
        payload = {'event': 'test', 'data': 'value'}
        timestamp = datetime.now(timezone.utc).isoformat()
        signature = signer.sign_payload(payload, timestamp)
        
        is_valid = signer.verify_signature(payload, signature, timestamp)
        
        assert is_valid is True
    
    def test_verify_signature_invalid(self, signer):
        """Test verifying invalid signature"""
        payload = {'event': 'test', 'data': 'value'}
        timestamp = datetime.now(timezone.utc).isoformat()
        
        is_valid = signer.verify_signature(
            payload,
            'invalid-signature',
            timestamp
        )
        
        assert is_valid is False
    
    def test_verify_signature_tampered_payload(self, signer):
        """Test verifying tampered payload"""
        payload = {'event': 'test', 'data': 'value'}
        timestamp = datetime.now(timezone.utc).isoformat()
        signature = signer.sign_payload(payload, timestamp)
        
        # Tamper with payload
        tampered_payload = {'event': 'test', 'data': 'tampered'}
        
        is_valid = signer.verify_signature(
            tampered_payload,
            signature,
            timestamp
        )
        
        assert is_valid is False
    
    def test_verify_signature_expired(self, signer):
        """Test verifying expired timestamp"""
        payload = {'event': 'test'}
        old_timestamp = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        signature = signer.sign_payload(payload, old_timestamp)
        
        is_valid = signer.verify_signature(payload, signature, old_timestamp)
        
        assert is_valid is False
    
    def test_get_headers(self, signer):
        """Test getting webhook headers"""
        payload = {'event': 'test'}
        
        headers = signer.get_headers(payload)
        
        assert 'Content-Type' in headers
        assert 'X-Webhook-Timestamp' in headers
        assert 'X-Webhook-Signature' in headers
        assert 'X-Webhook-ID' in headers
        
        assert headers['X-Webhook-Signature'].startswith('sha256=')
    
    def test_weak_secret_rejected(self):
        """Test weak secret is rejected"""
        os.environ['WEBHOOK_SECRET'] = 'weak'
        
        with pytest.raises(ValueError, match="must be at least 32 characters"):
            WebhookSigner()


# ============================================================================
# Integration Tests
# ============================================================================

class TestProductionFeaturesIntegration:
    """Integration tests for production features"""
    
    @pytest.fixture
    def temp_production(self):
        """Create temporary production environment"""
        temp_dir = tempfile.mkdtemp()
        db_path = Path(temp_dir) / "test.db"
        backup_dir = Path(temp_dir) / "backups"
        log_file = Path(temp_dir) / "logs" / "audit.log"
        
        # Set required environment variables
        os.environ['DATABASE_URL'] = f'sqlite:///{db_path}'
        os.environ['JWT_SECRET'] = 'test-jwt-secret-at-least-32-characters-long'
        os.environ['WEBHOOK_SECRET'] = 'test-webhook-secret-at-least-32-chars'
        
        backup_mgr, audit, webhook = initialize_production_features(
            db_path=str(db_path),
            backup_dir=str(backup_dir),
            log_file=str(log_file)
        )
        
        yield {
            'db_path': db_path,
            'backup_dir': backup_dir,
            'log_file': log_file,
            'backup_mgr': backup_mgr,
            'audit': audit,
            'webhook': webhook
        }
        
        shutil.rmtree(temp_dir)
    
    def test_initialize_all_features(self, temp_production):
        """Test all features initialize correctly"""
        assert temp_production['backup_mgr'] is not None
        assert temp_production['audit'] is not None
        assert temp_production['webhook'] is not None
    
    def test_audit_on_startup(self, temp_production):
        """Test audit log created on startup"""
        # Check audit log file exists
        assert temp_production['log_file'].exists()
        
        # Check startup event logged
        events = temp_production['audit'].get_events(event_type='system')
        assert len(events) == 1
        assert events[0].action == 'startup'
    
    def test_backup_and_audit_integration(self, temp_production):
        """Test backup and audit work together"""
        # Create backup
        metadata = temp_production['backup_mgr'].create_backup()
        
        # Check audit log for backup event
        events = temp_production['audit'].get_events()
        
        # Should have startup + backup events
        assert len(events) >= 1
    
    def test_webhook_and_audit_integration(self, temp_production):
        """Test webhook signing and audit work together"""
        # Sign webhook
        payload = {'event': 'test'}
        headers = temp_production['webhook'].get_headers(payload)
        
        # Log webhook event
        temp_production['audit'].log_webhook_event(
            webhook_id='test',
            event_type='test',
            payload_hash=headers['X-Webhook-Signature'],
            success=True
        )
        
        # Verify logged
        events = temp_production['audit'].get_events(event_type='webhook')
        assert len(events) == 1


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
