"""
delPHI Oracle - Two-Factor Authentication API Routes

Endpoints:
- POST /api/2fa/setup - Initialize 2FA setup
- POST /api/2fa/enable - Enable 2FA (verify first code)
- POST /api/2fa/verify - Verify 2FA code during login
- POST /api/2fa/disable - Disable 2FA
- POST /api/2fa/backup-codes - Regenerate backup codes
- GET /api/2fa/status - Get 2FA status
"""

from fastapi import APIRouter, HTTPException, Depends, Body, Request
from fastapi.responses import JSONResponse
from typing import Optional, Dict, Any
from pydantic import BaseModel, EmailStr

from ..core.two_factor import (
    setup_2fa,
    enable_2fa,
    verify_2fa,
    disable_2fa,
    regenerate_backup_codes,
    get_2fa_status
)
from ..core.security import verify_token, get_password_hash
from ..core.logging import logger

router = APIRouter(prefix="/api/2fa", tags=["2fa"])


class Setup2FARequest(BaseModel):
    """Request to set up 2FA"""
    email: EmailStr


class Enable2FARequest(BaseModel):
    """Request to enable 2FA"""
    code: str


class Verify2FARequest(BaseModel):
    """Request to verify 2FA code"""
    user_id: str
    code: str


class Disable2FARequest(BaseModel):
    """Request to disable 2FA"""
    code: str


class RegenerateBackupCodesRequest(BaseModel):
    """Request to regenerate backup codes"""
    code: str


@router.post("/setup")
async def api_setup_2fa(
    request: Setup2FARequest,
    user: Dict = Depends(verify_token)
):
    """
    Initialize 2FA setup for a user.
    
    Returns a secret, QR code, and backup codes.
    Backup codes should be saved by the user immediately.
    
    Requires authentication.
    """
    user_id = user.get("user_id") or user.get("email")
    
    if not user_id:
        raise HTTPException(
            status_code=400,
            detail="User ID not found in token"
        )
    
    logger.info(f"2FA setup requested for user {user_id}")
    
    result = setup_2fa(user_id, request.email)
    
    return {
        "success": True,
        "message": "2FA setup initiated. Save your backup codes!",
        "data": {
            "secret": result["secret"],
            "qr_code": result["qr_code"],
            "provisioning_uri": result["provisioning_uri"],
            # IMPORTANT: Backup codes returned only once
            "backup_codes": result["backup_codes"],
            "backup_codes_warning": "Save these codes now! They won't be shown again."
        }
    }


@router.post("/enable")
async def api_enable_2fa(
    request: Enable2FARequest,
    user: Dict = Depends(verify_token)
):
    """
    Enable 2FA after verifying the first code.
    
    After receiving backup codes from /setup, scan the QR code
    with your authenticator app and submit the first code here.
    
    Requires authentication.
    """
    user_id = user.get("user_id") or user.get("email")
    
    if not user_id:
        raise HTTPException(
            status_code=400,
            detail="User ID not found in token"
        )
    
    result = enable_2fa(user_id, request.code)
    
    if not result["success"]:
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Failed to enable 2FA")
        )
    
    return {
        "success": True,
        "message": "2FA enabled successfully"
    }


@router.post("/verify")
async def api_verify_2fa(request: Verify2FARequest):
    """
    Verify a 2FA code during login.
    
    This endpoint is called after successful password verification
    when 2FA is enabled for the account.
    
    Accepts both TOTP codes and backup codes.
    """
    result = verify_2fa(request.user_id, request.code)
    
    if not result["success"]:
        raise HTTPException(
            status_code=401,
            detail=result.get("error", "Invalid 2FA code")
        )
    
    return {
        "success": True,
        "message": "2FA verification successful",
        "method": result.get("method", "totp"),
        "remaining_backup_codes": result.get("remaining_codes")
    }


@router.post("/disable")
async def api_disable_2fa(
    request: Disable2FARequest,
    user: Dict = Depends(verify_token)
):
    """
    Disable 2FA.
    
    Requires current TOTP code for verification.
    
    Requires authentication.
    """
    user_id = user.get("user_id") or user.get("email")
    
    if not user_id:
        raise HTTPException(
            status_code=400,
            detail="User ID not found in token"
        )
    
    result = disable_2fa(user_id, request.code)
    
    if not result["success"]:
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Failed to disable 2FA")
        )
    
    return {
        "success": True,
        "message": "2FA disabled successfully"
    }


@router.post("/backup-codes")
async def api_regenerate_backup_codes(
    request: RegenerateBackupCodesRequest,
    user: Dict = Depends(verify_token)
):
    """
    Regenerate backup codes.
    
    Requires current TOTP code for verification.
    Old backup codes will be invalidated.
    
    Requires authentication.
    """
    user_id = user.get("user_id") or user.get("email")
    
    if not user_id:
        raise HTTPException(
            status_code=400,
            detail="User ID not found in token"
        )
    
    result = regenerate_backup_codes(user_id, request.code)
    
    if not result["success"]:
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Failed to regenerate backup codes")
        )
    
    return {
        "success": True,
        "message": "Backup codes regenerated. Save these codes now!",
        "backup_codes": result["backup_codes"],
        "warning": "Old backup codes are now invalid. Save these new codes!"
    }


@router.get("/status")
async def api_get_2fa_status(user: Dict = Depends(verify_token)):
    """
    Get 2FA status for the current user.
    
    Returns whether 2FA is enabled, backup codes remaining, etc.
    
    Requires authentication.
    """
    user_id = user.get("user_id") or user.get("email")
    
    if not user_id:
        raise HTTPException(
            status_code=400,
            detail="User ID not found in token"
        )
    
    status = get_2fa_status(user_id)
    
    return {
        "success": True,
        "status": status
    }


@router.get("/info")
async def api_get_2fa_info():
    """
    Get information about 2FA setup.
    
    Public endpoint with instructions for setting up 2FA.
    """
    return {
        "success": True,
        "info": {
            "description": "Two-Factor Authentication for delPHI Oracle",
            "supported_methods": [
                "TOTP (Time-based One-Time Password)",
                "Backup codes"
            ],
            "compatible_apps": [
                "Google Authenticator",
                "Authy",
                "Microsoft Authenticator",
                "1Password",
                "Any TOTP-compatible app"
            ],
            "setup_steps": [
                "1. Call POST /api/2fa/setup to initialize",
                "2. Save the backup codes (they won't be shown again)",
                "3. Scan the QR code with your authenticator app",
                "4. Call POST /api/2fa/enable with the code from your app",
                "5. 2FA is now enabled for your account"
            ],
            "login_flow": [
                "1. Enter username and password",
                "2. If 2FA is enabled, you'll be prompted for a code",
                "3. Enter the 6-digit code from your authenticator app",
                "4. Or use a backup code if you don't have access to your app"
            ]
        }
    }
