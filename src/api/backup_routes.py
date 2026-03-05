"""
delPHI Oracle - Backup and Restore API Routes

Endpoints:
- POST /api/backup/create - Create a new backup
- GET /api/backup/list - List all backups
- POST /api/backup/restore - Restore from backup
- DELETE /api/backup/delete/{backup_name} - Delete a backup
- GET /api/backup/stats - Get backup statistics
"""

from fastapi import APIRouter, HTTPException, Depends, Query, Body
from fastapi.responses import JSONResponse
from typing import Optional, List, Dict, Any
from pydantic import BaseModel

from ..core.backup import (
    backup_manager,
    create_backup,
    restore_backup,
    list_backups,
    get_backup_stats
)
from ..core.security import verify_token
from ..core.logging import logger

router = APIRouter(prefix="/api/backup", tags=["backup"])


class CreateBackupRequest(BaseModel):
    """Request to create a backup"""
    include_media: bool = False
    include_exports: bool = False
    description: str = ""


class RestoreBackupRequest(BaseModel):
    """Request to restore from backup"""
    backup_name: str
    verify_checksum: bool = True


@router.post("/create")
async def api_create_backup(
    request: CreateBackupRequest,
    user: Dict = Depends(verify_token)
):
    """
    Create a new backup of the delPHI database.
    
    Requires authentication.
    
    Args:
        include_media: Include media files in backup (default: false)
        include_exports: Include exported files in backup (default: false)
        description: Optional description for the backup
    """
    logger.info("Backup creation requested", extra={
        "user": user.get("email") if user else "anonymous",
        "include_media": request.include_media,
        "include_exports": request.include_exports
    })
    
    result = create_backup(
        include_media=request.include_media,
        include_exports=request.include_exports,
        description=request.description
    )
    
    if not result["success"]:
        raise HTTPException(
            status_code=500,
            detail=f"Backup failed: {result.get('error', 'Unknown error')}"
        )
    
    return JSONResponse(
        status_code=201,
        content={
            "success": True,
            "message": "Backup created successfully",
            "backup": {
                "name": result["backup_name"],
                "size_mb": result["size_mb"],
                "path": result["backup_path"],
                "metadata": result["metadata"]
            }
        }
    )


@router.get("/list")
async def api_list_backups(user: Dict = Depends(verify_token)):
    """
    List all available backups.
    
    Requires authentication.
    """
    backups = list_backups()
    
    return {
        "success": True,
        "backups": backups,
        "count": len(backups)
    }


@router.post("/restore")
async def api_restore_backup(
    request: RestoreBackupRequest,
    user: Dict = Depends(verify_token)
):
    """
    Restore from a backup.
    
    ⚠️ WARNING: This will overwrite current data!
    A safety backup is created before restore.
    
    Requires authentication.
    
    Args:
        backup_name: Name of the backup to restore
        verify_checksum: Verify backup integrity (default: true)
    """
    logger.warning("Backup restore requested", extra={
        "user": user.get("email") if user else "anonymous",
        "backup_name": request.backup_name,
        "verify_checksum": request.verify_checksum
    })
    
    # Find the backup
    backups = list_backups()
    backup = next((b for b in backups if b["name"] == request.backup_name), None)
    
    if not backup:
        raise HTTPException(
            status_code=404,
            detail=f"Backup not found: {request.backup_name}"
        )
    
    result = restore_backup(
        backup_path=backup["path"],
        verify_checksum=request.verify_checksum
    )
    
    if not result["success"]:
        raise HTTPException(
            status_code=500,
            detail=f"Restore failed: {result.get('error', 'Unknown error')}"
        )
    
    return {
        "success": True,
        "message": "Backup restored successfully",
        "restored": request.backup_name,
        "safety_backup": result.get("safety_backup")
    }


@router.delete("/delete/{backup_name}")
async def api_delete_backup(
    backup_name: str,
    user: Dict = Depends(verify_token)
):
    """
    Delete a backup.
    
    Requires authentication.
    
    Args:
        backup_name: Name of the backup to delete
    """
    result = backup_manager.delete_backup(backup_name)
    
    if not result["success"]:
        raise HTTPException(
            status_code=404,
            detail=result.get("error", "Failed to delete backup")
        )
    
    return {
        "success": True,
        "message": f"Backup deleted: {backup_name}"
    }


@router.get("/stats")
async def api_get_backup_stats(user: Dict = Depends(verify_token)):
    """
    Get backup statistics.
    
    Requires authentication.
    """
    stats = get_backup_stats()
    
    return {
        "success": True,
        "stats": stats
    }


@router.get("/health")
async def api_backup_health():
    """
    Check backup system health.
    
    Public endpoint - no authentication required.
    """
    try:
        stats = get_backup_stats()
        backup_dir_exists = backup_manager.backup_dir.exists()
        
        return {
            "status": "healthy",
            "backup_system": {
                "enabled": True,
                "backup_dir_exists": backup_dir_exists,
                "backup_dir": str(backup_manager.backup_dir),
                "total_backups": stats["total_backups"],
                "total_size_mb": stats["total_size_mb"]
            }
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e)
        }
