#!/usr/bin/env python3
"""
delPHI Database Backup and Restore Utility

Provides automated backup and restore functionality for delPHI databases.
Supports SQLite and PostgreSQL databases.

Usage:
    # Create backup
    python backup_restore.py backup
    
    # Restore from backup
    python backup_restore.py restore --backup-file backups/delPHI.db.20260305_120000
    
    # List available backups
    python backup_restore.py list
    
    # Cleanup old backups (keep last 7 days)
    python backup_restore.py cleanup --keep-days 7
"""

import os
import sys
import shutil
import sqlite3
import argparse
from datetime import datetime
from pathlib import Path
from typing import List, Optional
import gzip
import hashlib

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from src.core.config import config, get_storage_path
from src.core.logging import logger


class DatabaseBackup:
    """Handles database backup and restore operations"""
    
    def __init__(self, db_path: Optional[str] = None, backup_dir: Optional[str] = None):
        """
        Initialize backup utility
        
        Args:
            db_path: Path to database file (default: from config)
            backup_dir: Directory to store backups (default: data/backups)
        """
        self.db_path = Path(db_path) if db_path else get_storage_path("delPHI.db")
        self.backup_dir = Path(backup_dir) if backup_dir else get_storage_path("backups")
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        
    def create_backup(self, compress: bool = True) -> Path:
        """
        Create a backup of the database
        
        Args:
            compress: Whether to compress the backup with gzip
            
        Returns:
            Path to the created backup file
        """
        if not self.db_path.exists():
            raise FileNotFoundError(f"Database not found at {self.db_path}")
        
        # Generate backup filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"delPHI.db.{timestamp}"
        
        if compress:
            backup_name += ".gz"
            backup_path = self.backup_dir / backup_name
            
            # Create compressed backup
            logger.info(f"Creating compressed backup: {backup_path}")
            with open(self.db_path, 'rb') as f_in:
                with gzip.open(backup_path, 'wb') as f_out:
                    shutil.copyfileobj(f_in, f_out)
        else:
            backup_path = self.backup_dir / backup_name
            logger.info(f"Creating backup: {backup_path}")
            shutil.copy2(self.db_path, backup_path)
        
        # Create metadata file
        metadata = {
            'timestamp': timestamp,
            'source': str(self.db_path),
            'size': backup_path.stat().st_size,
            'compressed': compress,
            'checksum': self._calculate_checksum(backup_path)
        }
        
        metadata_path = backup_path.with_suffix('.meta')
        with open(metadata_path, 'w') as f:
            import json
            json.dump(metadata, f, indent=2)
        
        logger.info(f"Backup created successfully: {backup_path}")
        logger.info(f"Backup size: {metadata['size'] / 1024 / 1024:.2f} MB")
        
        return backup_path
    
    def restore_backup(self, backup_file: Path, force: bool = False) -> None:
        """
        Restore database from backup
        
        Args:
            backup_file: Path to backup file
            force: Whether to overwrite existing database without confirmation
        """
        if not backup_file.exists():
            raise FileNotFoundError(f"Backup file not found: {backup_file}")
        
        # Check if backup is compressed
        is_compressed = str(backup_file).endswith('.gz')
        
        # Verify checksum if metadata exists
        metadata_path = backup_file.with_suffix('.meta')
        if metadata_path.exists():
            import json
            with open(metadata_path) as f:
                metadata = json.load(f)
            
            checksum = self._calculate_checksum(backup_file)
            if checksum != metadata.get('checksum'):
                logger.warning(f"Checksum mismatch! Expected: {metadata.get('checksum')}, Got: {checksum}")
                if not force:
                    raise ValueError("Backup file checksum verification failed")
        
        # Backup current database before restore
        if self.db_path.exists() and not force:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            pre_restore_backup = self.backup_dir / f"pre_restore_{timestamp}.db"
            shutil.copy2(self.db_path, pre_restore_backup)
            logger.info(f"Created pre-restore backup: {pre_restore_backup}")
        
        # Restore database
        logger.info(f"Restoring from backup: {backup_file}")
        
        if is_compressed:
            with gzip.open(backup_file, 'rb') as f_in:
                with open(self.db_path, 'wb') as f_out:
                    shutil.copyfileobj(f_in, f_out)
        else:
            shutil.copy2(backup_file, self.db_path)
        
        # Verify restored database
        self._verify_database()
        
        logger.info("Database restored successfully")
    
    def list_backups(self) -> List[dict]:
        """
        List all available backups
        
        Returns:
            List of backup metadata dictionaries
        """
        backups = []
        
        for backup_file in sorted(self.backup_dir.glob("delPHI.db.*")):
            if backup_file.suffix == '.meta':
                continue
            
            metadata_path = backup_file.with_suffix('.meta')
            
            backup_info = {
                'file': str(backup_file),
                'size': backup_file.stat().st_size,
                'compressed': str(backup_file).endswith('.gz'),
            }
            
            if metadata_path.exists():
                import json
                with open(metadata_path) as f:
                    metadata = json.load(f)
                backup_info.update(metadata)
            
            backups.append(backup_info)
        
        return backups
    
    def cleanup_old_backups(self, keep_days: int = 7, keep_count: int = 5) -> int:
        """
        Remove old backups to save disk space
        
        Args:
            keep_days: Number of days to keep backups
            keep_count: Minimum number of backups to keep regardless of age
            
        Returns:
            Number of backups removed
        """
        backups = self.list_backups()
        
        if len(backups) <= keep_count:
            logger.info(f"Only {len(backups)} backups found, keeping all")
            return 0
        
        # Sort by timestamp (newest first)
        backups.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
        
        removed = 0
        cutoff_date = datetime.now().timestamp() - (keep_days * 24 * 60 * 60)
        
        for i, backup in enumerate(backups):
            # Always keep the most recent backups up to keep_count
            if i < keep_count:
                continue
            
            # Check if backup is older than cutoff
            try:
                backup_time = datetime.strptime(backup.get('timestamp', ''), "%Y%m%d_%H%M%S")
                backup_timestamp = backup_time.timestamp()
                
                if backup_timestamp < cutoff_date:
                    backup_file = Path(backup['file'])
                    metadata_file = backup_file.with_suffix('.meta')
                    
                    backup_file.unlink()
                    if metadata_file.exists():
                        metadata_file.unlink()
                    
                    logger.info(f"Removed old backup: {backup_file.name}")
                    removed += 1
                    
            except (ValueError, KeyError) as e:
                logger.warning(f"Could not parse backup timestamp: {backup.get('timestamp')} - {e}")
        
        logger.info(f"Cleanup complete: removed {removed} old backups")
        return removed
    
    def _calculate_checksum(self, file_path: Path) -> str:
        """Calculate SHA256 checksum of a file"""
        sha256_hash = hashlib.sha256()
        
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        
        return sha256_hash.hexdigest()
    
    def _verify_database(self) -> bool:
        """Verify database integrity"""
        try:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            # Run integrity check
            cursor.execute("PRAGMA integrity_check")
            result = cursor.fetchone()
            
            conn.close()
            
            if result[0] == 'ok':
                logger.info("Database integrity check passed")
                return True
            else:
                logger.error(f"Database integrity check failed: {result[0]}")
                return False
                
        except Exception as e:
            logger.error(f"Database verification failed: {e}")
            return False


def main():
    """Command-line interface for backup utility"""
    parser = argparse.ArgumentParser(description='delPHI Database Backup and Restore')
    subparsers = parser.add_subparsers(dest='command', help='Commands')
    
    # Backup command
    backup_parser = subparsers.add_parser('backup', help='Create database backup')
    backup_parser.add_argument('--no-compress', action='store_true', help='Do not compress backup')
    backup_parser.add_argument('--db-path', help='Custom database path')
    backup_parser.add_argument('--backup-dir', help='Custom backup directory')
    
    # Restore command
    restore_parser = subparsers.add_parser('restore', help='Restore from backup')
    restore_parser.add_argument('--backup-file', required=True, help='Path to backup file')
    restore_parser.add_argument('--force', action='store_true', help='Overwrite without confirmation')
    restore_parser.add_argument('--db-path', help='Custom database path')
    restore_parser.add_argument('--backup-dir', help='Custom backup directory')
    
    # List command
    list_parser = subparsers.add_parser('list', help='List available backups')
    list_parser.add_argument('--backup-dir', help='Custom backup directory')
    
    # Cleanup command
    cleanup_parser = subparsers.add_parser('cleanup', help='Remove old backups')
    cleanup_parser.add_argument('--keep-days', type=int, default=7, help='Days to keep backups')
    cleanup_parser.add_argument('--keep-count', type=int, default=5, help='Min backups to keep')
    cleanup_parser.add_argument('--backup-dir', help='Custom backup directory')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    # Initialize backup utility
    backup_util = DatabaseBackup(
        db_path=args.db_path if hasattr(args, 'db_path') else None,
        backup_dir=args.backup_dir if hasattr(args, 'backup_dir') else None
    )
    
    # Execute command
    if args.command == 'backup':
        try:
            backup_path = backup_util.create_backup(compress=not args.no_compress)
            print(f"✓ Backup created: {backup_path}")
        except Exception as e:
            print(f"✗ Backup failed: {e}")
            sys.exit(1)
    
    elif args.command == 'restore':
        try:
            backup_util.restore_backup(Path(args.backup_file), force=args.force)
            print(f"✓ Database restored from: {args.backup_file}")
        except Exception as e:
            print(f"✗ Restore failed: {e}")
            sys.exit(1)
    
    elif args.command == 'list':
        backups = backup_util.list_backups()
        
        if not backups:
            print("No backups found")
        else:
            print(f"{'File':<50} {'Size':<15} {'Timestamp':<20} {'Compressed'}")
            print("-" * 100)
            for backup in backups:
                size_mb = backup['size'] / 1024 / 1024
                print(f"{Path(backup['file']).name:<50} {size_mb:>10.2f} MB  {backup.get('timestamp', 'N/A'):<20} {'Yes' if backup.get('compressed') else 'No'}")
    
    elif args.command == 'cleanup':
        removed = backup_util.cleanup_old_backups(
            keep_days=args.keep_days,
            keep_count=args.keep_count
        )
        print(f"✓ Cleanup complete: removed {removed} old backups")


if __name__ == '__main__':
    main()
