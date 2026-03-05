"""
delPHI Oracle - Two-Factor Authentication (2FA/MFA) Module

Provides:
- TOTP (Time-based One-Time Password) generation
- QR code generation for authenticator apps
- 2FA setup and verification
- Backup codes generation and verification
- 2FA enforcement

Compatible with:
- Google Authenticator
- Authy
- Microsoft Authenticator
- Any TOTP-compatible app
"""

import os
import base64
import secrets
import hashlib
import hmac
import struct
import time
import json
from typing import Optional, Dict, List, Tuple, Any
from datetime import datetime, timedelta
from pathlib import Path

try:
    import pyqrcode
    QR_AVAILABLE = True
except ImportError:
    QR_AVAILABLE = False

from .logging import logger
from .config import config
from .security import verify_password, get_password_hash


class TOTPAuthenticator:
    """
    TOTP (RFC 6238) implementation for 2FA.
    
    Compatible with Google Authenticator, Authy, etc.
    """
    
    def __init__(self, issuer: str = "delPHI Oracle"):
        self.issuer = issuer
        self.digits = 6
        self.interval = 30  # seconds
        self.algorithm = "sha1"
    
    def generate_secret(self, length: int = 20) -> str:
        """
        Generate a random base32-encoded secret.
        
        Args:
            length: Length of raw secret in bytes
            
        Returns:
            Base32-encoded secret string
        """
        raw_secret = secrets.token_bytes(length)
        return base64.b32encode(raw_secret).decode('utf-8')
    
    def generate_totp(
        self,
        secret: str,
        timestamp: Optional[int] = None,
        interval: Optional[int] = None
    ) -> str:
        """
        Generate a TOTP code.
        
        Args:
            secret: Base32-encoded secret
            timestamp: Unix timestamp (default: current time)
            interval: Time interval in seconds (default: 30)
            
        Returns:
            6-digit TOTP code
        """
        if timestamp is None:
            timestamp = int(time.time())
        
        if interval is None:
            interval = self.interval
        
        # Calculate time counter
        counter = timestamp // interval
        
        # Decode secret
        try:
            key = base64.b32decode(secret.upper())
        except Exception as e:
            logger.error(f"Failed to decode secret: {e}")
            raise ValueError("Invalid secret format")
        
        # Pack counter as big-endian 8-byte integer
        counter_bytes = struct.pack(">Q", counter)
        
        # Generate HMAC-SHA1
        hmac_hash = hmac.new(
            key,
            counter_bytes,
            hashlib.sha1
        ).digest()
        
        # Dynamic truncation (RFC 4226)
        offset = hmac_hash[-1] & 0x0F
        code = struct.unpack(
            ">I",
            hmac_hash[offset:offset + 4]
        )[0] & 0x7FFFFFFF
        
        # Get 6-digit code
        code = code % (10 ** self.digits)
        
        return str(code).zfill(self.digits)
    
    def verify_totp(
        self,
        secret: str,
        code: str,
        window: int = 1
    ) -> bool:
        """
        Verify a TOTP code.
        
        Args:
            secret: Base32-encoded secret
            code: TOTP code to verify
            window: Number of intervals to check before/after current
            
        Returns:
            True if code is valid
        """
        current_time = int(time.time())
        
        # Check current and adjacent time windows
        for offset in range(-window, window + 1):
            expected_code = self.generate_totp(
                secret,
                timestamp=current_time + (offset * self.interval)
            )
            
            if hmac.compare_digest(code, expected_code):
                return True
        
        return False
    
    def generate_provisioning_uri(
        self,
        secret: str,
        account_name: str
    ) -> str:
        """
        Generate otpauth:// URI for QR code.
        
        Args:
            secret: Base32-encoded secret
            account_name: User's account name (email)
            
        Returns:
            otpauth:// URI
        """
        # URL encode issuer and account name
        issuer_encoded = self.issuer.replace(" ", "%20")
        account_encoded = account_name.replace(" ", "%20")
        
        return (
            f"otpauth://totp/{issuer_encoded}:{account_encoded}"
            f"?secret={secret}"
            f"&issuer={issuer_encoded}"
            f"&algorithm={self.algorithm.upper()}"
            f"&digits={self.digits}"
            f"&period={self.interval}"
        )
    
    def generate_qr_code(
        self,
        secret: str,
        account_name: str
    ) -> Optional[str]:
        """
        Generate QR code for authenticator app setup.
        
        Args:
            secret: Base32-encoded secret
            account_name: User's account name (email)
            
        Returns:
            PNG image as base64 string, or None if QR library not available
        """
        if not QR_AVAILABLE:
            logger.warning("PyQRCode not available. Install with: pip install pyqrcode[png]")
            return None
        
        uri = self.generate_provisioning_uri(secret, account_name)
        
        # Generate QR code
        qr = pyqrcode.create(uri, mode='binary')
        
        # Convert to PNG and then to base64
        import io
        buffer = io.BytesIO()
        qr.png(buffer, scale=8)
        png_data = buffer.getvalue()
        
        base64_qr = base64.b64encode(png_data).decode('utf-8')
        
        return base64_qr


class BackupCodeManager:
    """
    Manages backup codes for 2FA recovery.
    
    Backup codes are one-time use codes that can be used
    when the authenticator app is unavailable.
    """
    
    def __init__(self, code_length: int = 8, num_codes: int = 10):
        self.code_length = code_length
        self.num_codes = num_codes
    
    def generate_backup_codes(self) -> List[str]:
        """
        Generate a set of backup codes.
        
        Returns:
            List of backup codes
        """
        codes = []
        
        for _ in range(self.num_codes):
            # Generate random alphanumeric code
            code = secrets.token_urlsafe(self.code_length)
            # Make it more readable (remove special chars)
            code = ''.join(c for c in code if c.isalnum())[:self.code_length]
            codes.append(code)
        
        logger.info(f"Generated {len(codes)} backup codes")
        return codes
    
    def hash_backup_codes(self, codes: List[str]) -> List[str]:
        """
        Hash backup codes for secure storage.
        
        Args:
            codes: Plain text backup codes
            
        Returns:
            List of hashed codes
        """
        return [
            hashlib.sha256(code.encode()).hexdigest()
            for code in codes
        ]
    
    def verify_backup_code(
        self,
        code: str,
        hashed_codes: List[str]
    ) -> Tuple[bool, List[str]]:
        """
        Verify a backup code.
        
        Args:
            code: Code to verify
            hashed_codes: List of hashed codes
            
        Returns:
            Tuple of (is_valid, remaining_codes)
        """
        code_hash = hashlib.sha256(code.encode()).hexdigest()
        
        if code_hash in hashed_codes:
            # Remove used code
            remaining = [c for c in hashed_codes if c != code_hash]
            return True, remaining
        
        return False, hashed_codes


class TwoFactorAuth:
    """
    Main 2FA management class.
    
    Integrates TOTP and backup codes.
    """
    
    def __init__(self, storage_path: str = "data/2fa"):
        self.totp = TOTPAuthenticator()
        self.backup_codes = BackupCodeManager()
        self.storage_path = Path(storage_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)
    
    def setup_2fa(self, user_id: str, email: str) -> Dict[str, Any]:
        """
        Set up 2FA for a user.
        
        Args:
            user_id: Unique user identifier
            email: User's email address
            
        Returns:
            Dict with secret, QR code, and backup codes
        """
        # Generate secret
        secret = self.totp.generate_secret()
        
        # Generate QR code
        qr_code = self.totp.generate_qr_code(secret, email)
        
        # Generate backup codes
        backup_codes = self.backup_codes.generate_backup_codes()
        hashed_codes = self.backup_codes.hash_backup_codes(backup_codes)
        
        # Store 2FA data (not enabled yet - pending verification)
        self._store_2fa_data(user_id, {
            "secret": secret,
            "backup_codes": hashed_codes,
            "created_at": datetime.now().isoformat(),
            "enabled": False,
            "pending": True
        })
        
        logger.info(f"2FA setup initiated for user {user_id}")
        
        return {
            "secret": secret,
            "qr_code": qr_code,
            "backup_codes": backup_codes,  # Return plain codes ONCE
            "provisioning_uri": self.totp.generate_provisioning_uri(secret, email)
        }
    
    def enable_2fa(self, user_id: str, code: str) -> Dict[str, Any]:
        """
        Enable 2FA after verifying the first code.
        
        Args:
            user_id: User identifier
            code: First TOTP code from authenticator app
            
        Returns:
            Dict with success status
        """
        data = self._load_2fa_data(user_id)
        
        if not data:
            return {
                "success": False,
                "error": "2FA not set up for this user"
            }
        
        if not data.get("pending"):
            return {
                "success": False,
                "error": "2FA already enabled"
            }
        
        # Verify the code
        if not self.totp.verify_totp(data["secret"], code):
            return {
                "success": False,
                "error": "Invalid verification code"
            }
        
        # Enable 2FA
        data["enabled"] = True
        data["pending"] = False
        data["enabled_at"] = datetime.now().isoformat()
        
        self._store_2fa_data(user_id, data)
        
        logger.info(f"2FA enabled for user {user_id}")
        
        return {
            "success": True,
            "message": "2FA enabled successfully"
        }
    
    def verify_2fa(self, user_id: str, code: str) -> Dict[str, Any]:
        """
        Verify a 2FA code (TOTP or backup code).
        
        Args:
            user_id: User identifier
            code: TOTP or backup code
            
        Returns:
            Dict with verification result
        """
        data = self._load_2fa_data(user_id)
        
        if not data or not data.get("enabled"):
            return {
                "success": False,
                "error": "2FA not enabled"
            }
        
        # Try TOTP first
        if self.totp.verify_totp(data["secret"], code):
            return {
                "success": True,
                "method": "totp"
            }
        
        # Try backup codes
        valid, remaining_codes = self.backup_codes.verify_backup_code(
            code,
            data["backup_codes"]
        )
        
        if valid:
            # Update stored codes
            data["backup_codes"] = remaining_codes
            self._store_2fa_data(user_id, data)
            
            logger.info(f"Backup code used by user {user_id}")
            
            return {
                "success": True,
                "method": "backup_code",
                "remaining_codes": len(remaining_codes)
            }
        
        return {
            "success": False,
            "error": "Invalid code"
        }
    
    def disable_2fa(self, user_id: str, code: str) -> Dict[str, Any]:
        """
        Disable 2FA (requires verification).
        
        Args:
            user_id: User identifier
            code: Current TOTP code for verification
            
        Returns:
            Dict with result
        """
        data = self._load_2fa_data(user_id)
        
        if not data:
            return {
                "success": False,
                "error": "2FA not configured"
            }
        
        # Verify current code
        if not self.totp.verify_totp(data["secret"], code):
            return {
                "success": False,
                "error": "Invalid verification code"
            }
        
        # Disable 2FA
        data["enabled"] = False
        data["disabled_at"] = datetime.now().isoformat()
        
        self._store_2fa_data(user_id, data)
        
        logger.info(f"2FA disabled for user {user_id}")
        
        return {
            "success": True,
            "message": "2FA disabled successfully"
        }
    
    def regenerate_backup_codes(
        self,
        user_id: str,
        verify_code: str
    ) -> Dict[str, Any]:
        """
        Regenerate backup codes (requires TOTP verification).
        
        Args:
            user_id: User identifier
            verify_code: Current TOTP code
            
        Returns:
            Dict with new backup codes
        """
        data = self._load_2fa_data(user_id)
        
        if not data or not data.get("enabled"):
            return {
                "success": False,
                "error": "2FA not enabled"
            }
        
        # Verify TOTP
        if not self.totp.verify_totp(data["secret"], verify_code):
            return {
                "success": False,
                "error": "Invalid verification code"
            }
        
        # Generate new codes
        new_codes = self.backup_codes.generate_backup_codes()
        hashed_codes = self.backup_codes.hash_backup_codes(new_codes)
        
        data["backup_codes"] = hashed_codes
        data["backup_codes_regenerated_at"] = datetime.now().isoformat()
        
        self._store_2fa_data(user_id, data)
        
        logger.info(f"Backup codes regenerated for user {user_id}")
        
        return {
            "success": True,
            "backup_codes": new_codes  # Return plain codes ONCE
        }
    
    def get_2fa_status(self, user_id: str) -> Dict[str, Any]:
        """
        Get 2FA status for a user.
        
        Args:
            user_id: User identifier
            
        Returns:
            Dict with 2FA status
        """
        data = self._load_2fa_data(user_id)
        
        if not data:
            return {
                "enabled": False,
                "configured": False
            }
        
        return {
            "enabled": data.get("enabled", False),
            "configured": True,
            "pending": data.get("pending", False),
            "backup_codes_remaining": len(data.get("backup_codes", [])),
            "enabled_at": data.get("enabled_at"),
            "last_used": data.get("last_used_at")
        }
    
    def _store_2fa_data(self, user_id: str, data: Dict[str, Any]) -> None:
        """Store 2FA data securely"""
        # In production, this should be encrypted at rest
        file_path = self.storage_path / f"{user_id}.json"
        
        with open(file_path, 'w') as f:
            json.dump(data, f, indent=2)
        
        # Set restrictive file permissions
        os.chmod(file_path, 0o600)
    
    def _load_2fa_data(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Load 2FA data"""
        file_path = self.storage_path / f"{user_id}.json"
        
        if not file_path.exists():
            return None
        
        with open(file_path, 'r') as f:
            return json.load(f)


# Global 2FA instance
two_factor_auth = TwoFactorAuth()


# Convenience functions
def setup_2fa(user_id: str, email: str) -> Dict[str, Any]:
    """Set up 2FA for a user"""
    return two_factor_auth.setup_2fa(user_id, email)


def enable_2fa(user_id: str, code: str) -> Dict[str, Any]:
    """Enable 2FA"""
    return two_factor_auth.enable_2fa(user_id, code)


def verify_2fa(user_id: str, code: str) -> Dict[str, Any]:
    """Verify 2FA code"""
    return two_factor_auth.verify_2fa(user_id, code)


def disable_2fa(user_id: str, code: str) -> Dict[str, Any]:
    """Disable 2FA"""
    return two_factor_auth.disable_2fa(user_id, code)


def get_2fa_status(user_id: str) -> Dict[str, Any]:
    """Get 2FA status"""
    return two_factor_auth.get_2fa_status(user_id)
