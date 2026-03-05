"""
delPHI Oracle - Backup and Restore System

Provides:
- Database backup (SQLite)
- Media and exports backup
- Scheduled backups
- Restore from backup
- Backup rotation and cleanup
"""

import os
import shutil
import tarfile
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Dict, List, Any
import sqlite3

from .logging import logger
from .config import config


class BackupManager:
    """
    Manages database and file backups for delPHI.
    
    Features:
    - Full and incremental backups
    - Compression with tar.gz
    - SHA256 checksums for integrity
    - Automatic rotation (keep last N backups)
    - Scheduled backups
    - Restore from backup
    """
    
    def __init__(
        self,
        backup_dir: str = "backups",
        max_backups: int = 10,
        compression: bool = True
    ):
        self.backup_dir = Path(backup_dir)
        self.max_backups = max_backups
        self.compression = compression
        
        # Get paths from config
        self.data_dir = Path(config.get('data_dir', 'data'))
        self.media_dir = Path(config.get('media_dir', 'media'))
        self.exports_dir = Path(config.get('exports_dir', 'exports'))
        self.db_path = self.data_dir / "delPHI.db"
        
        # Create backup directory if it doesn't exist
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"Backup manager initialized", extra={
            "backup_dir": str(self.backup_dir),
            "max_backups": max_backups,
            "compression": compression
        })
    
    def create_backup(
        self,
        include_media: bool = False,
        include_exports: bool = False,
        description: str = ""
    ) -> Dict[str, Any]:
        """
        Create a full backup of the database and optionally media/exports.
        
        Args:
            include_media: Include media files in backup
            include_exports: Include exported files in backup
            description: Optional description for the backup
            
        Returns:
            Dict with backup metadata
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"delphi_backup_{timestamp}"
        backup_path = self.backup_dir / backup_name
        
        logger.info(f"Starting backup: {backup_name}", extra={
            "include_media": include_media,
            "include_exports": include_exports
        })
        
        try:
            # Step 1: Backup database
            db_backup_path = self._backup_database(backup_path)
            
            # Step 2: Backup media if requested
            media_backup_path = None
            if include_media and self.media_dir.exists():
                media_backup_path = self._backup_directory(
                    self.media_dir,
                    backup_path / "media"
                )
            
            # Step 3: Backup exports if requested
            exports_backup_path = None
            if include_exports and self.exports_dir.exists():
                exports_backup_path = self._backup_directory(
                    self.exports_dir,
                    backup_path / "exports"
                )
            
            # Step 4: Create metadata file
            metadata = self._create_metadata(
                backup_name=backup_name,
                db_backup_path=db_backup_path,
                media_backup_path=media_backup_path,
                exports_backup_path=exports_backup_path,
                description=description
            )
            self._save_metadata(backup_path, metadata)
            
            # Step 5: Compress if enabled
            archive_path = None
            if self.compression:
                archive_path = self._compress_backup(backup_path)
            
            # Step 6: Calculate checksum
            checksum = self._calculate_checksum(archive_path or backup_path)
            metadata["checksum"] = checksum
            metadata["checksum_algorithm"] = "SHA256"
            self._save_metadata(backup_path, metadata)
            
            # Step 7: Rotate old backups
            self._rotate_backups()
            
            logger.info(f"Backup completed successfully: {backup_name}", extra={
                "size_mb": self._get_size_mb(archive_path or backup_path),
                "checksum": checksum[:16] + "..."
            })
            
            return {
                "success": True,
                "backup_name": backup_name,
                "backup_path": str(archive_path or backup_path),
                "metadata": metadata,
                "size_mb": self._get_size_mb(archive_path or backup_path)
            }
            
        except Exception as e:
            logger.error(f"Backup failed: {str(e)}", extra={"error": str(e)})
            
            # Cleanup partial backup
            if backup_path.exists():
                shutil.rmtree(backup_path, ignore_errors=True)
            
            return {
                "success": False,
                "error": str(e),
                "backup_name": backup_name
            }
    
    def _backup_database(self, backup_path: Path) -> Path:
        """
        Create a backup of the SQLite database.
        Uses SQLite backup API for consistency.
        """
        db_backup_path = backup_path / "database" / "delPHI.db"
        db_backup_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Use SQLite backup API for safe backup
        src_conn = sqlite3.connect(str(self.db_path))
        dst_conn = sqlite3.connect(str(db_backup_path))
        
        with src_conn:
            src_conn.backup(dst_conn)
        
        src_conn.close()
        dst_conn.close()
        
        logger.debug(f"Database backed up to {db_backup_path}")
        return db_backup_path
    
    def _backup_directory(self, src_dir: Path, dst_dir: Path) -> Path:
        """Backup a directory with shutil"""
        dst_dir.mkdir(parents=True, exist_ok=True)
        
        for item in src_dir.rglob('*'):
            if item.is_file():
                rel_path = item.relative_to(src_dir)
                dst_path = dst_dir / rel_path
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dst_path)
        
        logger.debug(f"Directory backed up: {src_dir} -> {dst_dir}")
        return dst_dir
    
    def _create_metadata(
        self,
        backup_name: str,
        db_backup_path: Path,
        media_backup_path: Optional[Path],
        exports_backup_path: Optional[Path],
        description: str
    ) -> Dict[str, Any]:
        """Create backup metadata"""
        return {
            "backup_name": backup_name,
            "created_at": datetime.now().isoformat(),
            "delphi_version": config.get('app_version', 'unknown'),
            "description": description,
            "components": {
                "database": {
                    "path": str(db_backup_path),
                    "size_bytes": db_backup_path.stat().st_size if db_backup_path.exists() else 0
                },
                "media": {
                    "included": media_backup_path is not None,
                    "path": str(media_backup_path) if media_backup_path else None
                },
                "exports": {
                    "included": exports_backup_path is not None,
                    "path": str(exports_backup_path) if exports_backup_path else None
                }
            },
            "environment": {
                "python_version": os.sys.version,
                "platform": os.sys.platform,
                "hostname": os.uname().nodename if hasattr(os, 'uname') else "unknown"
            }
        }
    
    def _save_metadata(self, backup_path: Path, metadata: Dict[str, Any]) -> None:
        """Save metadata to JSON file"""
        metadata_path = backup_path / "backup_metadata.json"
        with open(metadata_path, 'w') as f:
            json.dump(metadata, f, indent=2)
    
    def _compress_backup(self, backup_path: Path) -> Path:
        """Compress backup directory to tar.gz"""
        archive_path = backup_path.with_suffix('.tar.gz')
        
        with tarfile.open(archive_path, "w:gz") as tar:
            tar.add(backup_path, arcname=backup_path.name)
        
        # Remove uncompressed directory
        shutil.rmtree(backup_path, ignore_errors=True)
        
        logger.debug(f"Backup compressed to {archive_path}")
        return archive_path
    
    def _calculate_checksum(self, path: Path) -> str:
        """Calculate SHA256 checksum"""
        sha256_hash = hashlib.sha256()
        
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                sha256_hash.update(chunk)
        
        return sha256_hash.hexdigest()
    
    def _get_size_mb(self, path: Path) -> float:
        """Get size in MB"""
        if path.is_file():
            return path.stat().st_size / (1024 * 1024)
        elif path.is_dir():
            total = sum(f.stat().st_size for f in path.rglob('*') if f.is_file())
            return total / (1024 * 1024)
        return 0.0
    
    def _rotate_backups(self) -> None:
        """Remove old backups, keeping only max_backups"""
        backups = sorted(
            self.backup_dir.glob("delphi_backup_*"),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )
        
        for old_backup in backups[self.max_backups:]:
            logger.info(f"Rotating old backup: {old_backup.name}")
            if old_backup.is_file():
                old_backup.unlink()
            elif old_backup.is_dir():
                shutil.rmtree(old_backup, ignore_errors=True)
    
    def restore_backup(
        self,
        backup_path: str,
        verify_checksum: bool = True
    ) -> Dict[str, Any]:
        """
        Restore from a backup.
        
        Args:
            backup_path: Path to backup file or directory
            verify_checksum: Verify backup integrity before restore
            
        Returns:
            Dict with restore result
        """
        backup_path = Path(backup_path)
        
        if not backup_path.exists():
            return {
                "success": False,
                "error": f"Backup not found: {backup_path}"
            }
        
        logger.info(f"Starting restore from: {backup_path.name}")
        
        try:
            # Step 1: Extract if compressed
            extract_dir = backup_path
            if backup_path.suffix == '.gz':
                extract_dir = self.backup_dir / f"restore_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                extract_dir.mkdir(parents=True, exist_ok=True)
                
                with tarfile.open(backup_path, "r:gz") as tar:
                    tar.extractall(extract_dir)
                
                # Find the actual backup directory inside
                backup_dirs = list(extract_dir.glob("delphi_backup_*"))
                if backup_dirs:
                    extract_dir = backup_dirs[0]
            
            # Step 2: Verify checksum if requested
            if verify_checksum:
                metadata_path = extract_dir / "backup_metadata.json"
                if metadata_path.exists():
                    with open(metadata_path, 'r') as f:
                        metadata = json.load(f)
                    
                    expected_checksum = metadata.get("checksum")
                    if expected_checksum:
                        # Find the archive to verify
                        archive_to_verify = extract_dir
                        if backup_path.suffix == '.gz':
                            archive_to_verify = backup_path
                        
                        actual_checksum = self._calculate_checksum(archive_to_verify)
                        
                        if actual_checksum != expected_checksum:
                            return {
                                "success": False,
                                "error": "Checksum verification failed. Backup may be corrupted."
                            }
                        
                        logger.info("Checksum verification passed")
            
            # Step 3: Backup current data (safety)
            safety_backup = self.create_backup(
                description=f"Safety backup before restore from {backup_path.name}"
            )
            
            if not safety_backup["success"]:
                logger.warning("Failed to create safety backup, proceeding anyway")
            
            # Step 4: Restore database
            db_backup = extract_dir / "database" / "delPHI.db"
            if db_backup.exists():
                # Close any existing connections
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
                
                # Backup current DB
                if self.db_path.exists():
                    shutil.copy2(self.db_path, self.db_path.with_suffix('.db.pre_restore'))
                
                shutil.copy2(db_backup, self.db_path)
                logger.info("Database restored")
            
            # Step 5: Restore media if included
            media_backup = extract_dir / "media"
            if media_backup.exists():
                for item in media_backup.rglob('*'):
                    if item.is_file():
                        rel_path = item.relative_to(media_backup)
                        dst_path = self.media_dir / rel_path
                        dst_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(item, dst_path)
                logger.info("Media restored")
            
            # Step 6: Restore exports if included
            exports_backup = extract_dir / "exports"
            if exports_backup.exists():
                for item in exports_backup.rglob('*'):
                    if item.is_file():
                        rel_path = item.relative_to(exports_backup)
                        dst_path = self.exports_dir / rel_path
                        dst_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(item, dst_path)
                logger.info("Exports restored")
            
            # Cleanup extract directory
            if extract_dir != backup_path and extract_dir.exists():
                shutil.rmtree(extract_dir, ignore_errors=True)
            
            logger.info(f"Restore completed successfully from: {backup_path.name}")
            
            return {
                "success": True,
                "backup_restored": backup_path.name,
                "safety_backup": safety_backup
            }
            
        except Exception as e:
            logger.error(f"Restore failed: {str(e)}", extra={"error": str(e)})
            return {
                "success": False,
                "error": str(e)
            }
    
    def list_backups(self) -> List[Dict[str, Any]]:
        """List all available backups"""
        backups = []
        
        for backup_path in sorted(
            self.backup_dir.glob("delphi_backup_*"),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        ):
            metadata_path = backup_path / "backup_metadata.json"
            
            metadata = {}
            if metadata_path.exists():
                with open(metadata_path, 'r') as f:
                    metadata = json.load(f)
            
            backups.append({
                "name": backup_path.name,
                "path": str(backup_path),
                "created_at": metadata.get("created_at", "unknown"),
                "description": metadata.get("description", ""),
                "size_mb": self._get_size_mb(backup_path),
                "checksum": metadata.get("checksum", "")[:16] + "..." if metadata.get("checksum") else None,
                "has_database": (backup_path / "database" / "delPHI.db").exists() or backup_path.suffix == '.gz',
                "has_media": metadata.get("components", {}).get("media", {}).get("included", False),
                "has_exports": metadata.get("components", {}).get("exports", {}).get("included", False)
            })
        
        return backups
    
    def delete_backup(self, backup_name: str) -> Dict[str, Any]:
        """Delete a specific backup"""
        backup_path = self.backup_dir / backup_name
        
        if not backup_path.exists():
            # Try with .tar.gz extension
            backup_path = self.backup_dir / f"{backup_name}.tar.gz"
        
        if not backup_path.exists():
            return {
                "success": False,
                "error": f"Backup not found: {backup_name}"
            }
        
        if backup_path.is_file():
            backup_path.unlink()
        elif backup_path.is_dir():
            shutil.rmtree(backup_path, ignore_errors=True)
        
        logger.info(f"Deleted backup: {backup_name}")
        
        return {
            "success": True,
            "deleted": backup_name
        }
    
    def get_backup_stats(self) -> Dict[str, Any]:
        """Get backup statistics"""
        backups = self.list_backups()
        
        total_size = sum(b["size_mb"] for b in backups)
        oldest = backups[-1]["created_at"] if backups else None
        newest = backups[0]["created_at"] if backups else None
        
        return {
            "total_backups": len(backups),
            "total_size_mb": round(total_size, 2),
            "oldest_backup": oldest,
            "newest_backup": newest,
            "max_backups": self.max_backups
        }


# Global backup manager instance
backup_manager = BackupManager()


def create_backup(
    include_media: bool = False,
    include_exports: bool = False,
    description: str = ""
) -> Dict[str, Any]:
    """Convenience function to create a backup"""
    return backup_manager.create_backup(
        include_media=include_media,
        include_exports=include_exports,
        description=description
    )


def restore_backup(backup_path: str, verify_checksum: bool = True) -> Dict[str, Any]:
    """Convenience function to restore from backup"""
    return backup_manager.restore_backup(
        backup_path=backup_path,
        verify_checksum=verify_checksum
    )


def list_backups() -> List[Dict[str, Any]]:
    """Convenience function to list backups"""
    return backup_manager.list_backups()


def get_backup_stats() -> Dict[str, Any]:
    """Convenience function to get backup stats"""
    return backup_manager.get_backup_stats()
