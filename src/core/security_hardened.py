"""
delPHI Oracle - Security Hardening Module
Complete security implementation with authentication, authorization, and protection

Security Features:
- JWT authentication with proper expiration
- API key management
- Rate limiting with Redis
- CORS configuration
- Input validation
- SQL injection prevention
- XSS protection
- Request sanitization
"""

from typing import Optional, Dict, List, Any, Callable
from datetime import datetime, timedelta
import hashlib
import secrets
import os
import re
import html

from fastapi import HTTPException, status, Depends, Request, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials, APIKeyHeader
from pydantic import BaseModel, SecretStr, Field, validator
import jwt
from passlib.context import CryptContext

from ..core.config import config, get_api_key
from ..core.logging import logger
from ..storage.sqlite_manager import sqlite_manager
from ..core.production_utils import prod


# ==================== Password Hashing ====================

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against hash"""
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except Exception as e:
        logger.error("Password verification failed", error=str(e))
        return False


def get_password_hash(password: str) -> str:
    """Hash password using bcrypt"""
    return pwd_context.hash(password)


# ==================== JWT Authentication ====================

class TokenData(BaseModel):
    """JWT token payload"""
    user_id: str
    email: str
    role: str = "user"
    scopes: List[str] = []


class JWTPayload(BaseModel):
    """JWT payload schema"""
    sub: str  # subject (user ID)
    email: str
    role: str = "user"
    exp: datetime
    iat: datetime
    scopes: List[str] = []


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """
    Create JWT access token with proper expiration.
    
    Args:
        data: Token payload data (must include 'sub' for user ID)
        expires_delta: Token expiration time
    
    Returns:
        JWT token string
    """
    to_encode = data.copy()
    
    # Ensure required fields
    if 'sub' not in to_encode:
        raise ValueError("Token data must include 'sub' (user ID)")
    
    # Set expiration
    expire = datetime.utcnow() + (expires_delta or timedelta(hours=24))
    to_encode.update({
        "exp": expire,
        "iat": datetime.utcnow()
    })
    
    # Get secret key
    secret_key = (
        get_api_key("jwt_secret") or
        os.getenv("DELPHI_JWT_SECRET") or
        secrets.token_urlsafe(32)
    )
    
    # Validate secret key strength
    if len(secret_key) < 32:
        logger.warning("JWT secret key is too short, generating secure key")
        secret_key = secrets.token_urlsafe(32)
    
    encoded_jwt = jwt.encode(to_encode, secret_key, algorithm="HS256")
    return encoded_jwt


def verify_token(token: str) -> Optional[TokenData]:
    """
    Verify JWT token and return payload.
    
    Args:
        token: JWT token string
    
    Returns:
        TokenData if valid, None otherwise
    """
    try:
        secret_key = (
            get_api_key("jwt_secret") or
            os.getenv("DELPHI_JWT_SECRET") or
            secrets.token_urlsafe(32)
        )
        
        payload = jwt.decode(token, secret_key, algorithms=["HS256"])
        
        # Validate required fields
        user_id = payload.get("sub")
        email = payload.get("email")
        
        if user_id is None or email is None:
            return None
        
        return TokenData(
            user_id=user_id,
            email=email,
            role=payload.get("role", "user"),
            scopes=payload.get("scopes", [])
        )
        
    except jwt.ExpiredSignatureError:
        logger.warning("Token expired")
        return None
    except jwt.InvalidTokenError as e:
        logger.warning("Invalid token", error=str(e))
        return None


# ==================== API Key Management ====================

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def generate_api_key() -> str:
    """Generate secure API key"""
    return f"delphi_{secrets.token_urlsafe(32)}"


def hash_api_key(api_key: str) -> str:
    """Hash API key for storage"""
    return hashlib.sha256(api_key.encode()).hexdigest()


def create_api_key_record(user_id: str, name: str, 
                         expires_in_days: Optional[int] = None) -> Dict:
    """
    Create new API key record.
    
    Args:
        user_id: User ID
        name: Key name/description
        expires_in_days: Days until expiration (None for no expiry)
    
    Returns:
        API key record with plain key (store hash in DB)
    """
    plain_key = generate_api_key()
    hashed_key = hash_api_key(plain_key)
    
    expires_at = None
    if expires_in_days:
        expires_at = datetime.utcnow() + timedelta(days=expires_in_days)
    
    # Store in database
    sqlite_manager.execute("""
        INSERT INTO api_keys (user_id, name, key_hash, expires_at, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, name, hashed_key, expires_at.isoformat() if expires_at else None, 
          datetime.utcnow().isoformat()))
    
    logger.info("API key created", user_id=user_id, name=name)
    
    return {
        "key": plain_key,  # Only shown once
        "name": name,
        "created_at": datetime.utcnow().isoformat(),
        "expires_at": expires_at.isoformat() if expires_at else None
    }


def verify_api_key(api_key: str) -> Optional[Dict]:
    """
    Verify API key and return user info.
    
    Args:
        api_key: Plain API key string
    
    Returns:
        User info dict if valid, None otherwise
    """
    try:
        hashed_key = hash_api_key(api_key)
        
        row = sqlite_manager.fetch_one("""
            SELECT user_id, name, expires_at, is_active
            FROM api_keys
            WHERE key_hash = ?
        """, (hashed_key,))
        
        if not row:
            return None
        
        user_id, name, expires_at, is_active = row
        
        # Check if active
        if not is_active:
            logger.warning("API key is revoked", user_id=user_id)
            return None
        
        # Check expiration
        if expires_at:
            expiry = datetime.fromisoformat(expires_at)
            if datetime.utcnow() > expiry:
                logger.warning("API key expired", user_id=user_id)
                return None
        
        return {
            "user_id": user_id,
            "api_key_name": name
        }
        
    except Exception as e:
        logger.error("API key verification failed", error=str(e))
        return None


# ==================== User Management ====================

def init_users_table():
    """Initialize users and API keys tables"""
    sqlite_manager.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            name TEXT,
            role TEXT DEFAULT 'user',
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            last_login TEXT
        )
    """)
    
    sqlite_manager.execute("""
        CREATE TABLE IF NOT EXISTS api_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            name TEXT NOT NULL,
            key_hash TEXT UNIQUE NOT NULL,
            expires_at TEXT,
            created_at TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            last_used_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    
    sqlite_manager.execute("""
        CREATE TABLE IF NOT EXISTS login_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ip_address TEXT NOT NULL,
            email TEXT,
            attempt_time TEXT NOT NULL,
            success INTEGER DEFAULT 0
        )
    """)
    
    # Create indexes
    sqlite_manager.execute("CREATE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys(key_hash)")
    sqlite_manager.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON users(email)")
    sqlite_manager.execute("CREATE INDEX IF NOT EXISTS idx_login_attempts_ip ON login_attempts(ip_address)")
    
    logger.info("Security tables initialized")


def create_user(email: str, password: str, name: Optional[str] = None) -> Optional[Dict]:
    """
    Create new user.
    
    Args:
        email: User email
        password: Plain text password
        name: Optional display name
    
    Returns:
        User dict or None if exists
    """
    import uuid
    
    # Check if user exists
    existing = sqlite_manager.fetch_one(
        "SELECT id FROM users WHERE email = ?",
        (email,)
    )
    
    if existing:
        logger.warning("User registration failed - email exists", email=email)
        return None
    
    user_id = str(uuid.uuid4())
    password_hash = get_password_hash(password)
    
    sqlite_manager.execute("""
        INSERT INTO users (id, email, password_hash, name, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, email, password_hash, name, datetime.utcnow().isoformat()))
    
    logger.info("User created", user_id=user_id, email=email)
    
    return {
        "id": user_id,
        "email": email,
        "name": name,
        "role": "user"
    }


def authenticate_user(email: str, password: str) -> Optional[Dict]:
    """
    Authenticate user with email and password.
    
    Args:
        email: User email
        password: Plain text password
    
    Returns:
        User dict if authenticated, None otherwise
    """
    row = sqlite_manager.fetch_one(
        "SELECT id, email, password_hash, name, role, is_active FROM users WHERE email = ?",
        (email,)
    )
    
    if not row:
        logger.warning("Authentication failed - user not found", email=email)
        return None
    
    user_id, user_email, password_hash, name, role, is_active = row
    
    if not is_active:
        logger.warning("Authentication failed - user inactive", email=email)
        return None
    
    if not verify_password(password, password_hash):
        logger.warning("Authentication failed - wrong password", email=email)
        return None
    
    # Update last login
    sqlite_manager.execute(
        "UPDATE users SET last_login = ? WHERE id = ?",
        (datetime.utcnow().isoformat(), user_id)
    )
    
    return {
        "id": user_id,
        "email": user_email,
        "name": name,
        "role": role
    }


def get_user_by_id(user_id: str) -> Optional[Dict]:
    """Get user by ID"""
    row = sqlite_manager.fetch_one(
        "SELECT id, email, name, role, is_active, created_at, last_login FROM users WHERE id = ?",
        (user_id,)
    )
    
    if row:
        return {
            "id": row[0],
            "email": row[1],
            "name": row[2],
            "role": row[3],
            "is_active": bool(row[4]),
            "created_at": row[5],
            "last_login": row[6]
        }
    return None


# ==================== Authentication Dependencies ====================

security = HTTPBearer(auto_error=False)


async def get_current_user_from_jwt(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)
) -> Optional[Dict]:
    """Get current user from JWT token"""
    if not credentials:
        return None
    
    token_data = verify_token(credentials.credentials)
    if not token_data:
        return None
    
    user = get_user_by_id(token_data.user_id)
    return user


async def get_current_user_from_api_key(
    api_key: Optional[str] = Depends(api_key_header)
) -> Optional[Dict]:
    """Get current user from API key"""
    if not api_key:
        return None
    
    key_data = verify_api_key(api_key)
    if not key_data:
        return None
    
    user = get_user_by_id(key_data['user_id'])
    return user


async def get_current_user(
    jwt_user: Optional[Dict] = Depends(get_current_user_from_jwt),
    api_key_user: Optional[Dict] = Depends(get_current_user_from_api_key)
) -> Optional[Dict]:
    """Get current user from JWT or API key"""
    return jwt_user or api_key_user


async def get_current_active_user(
    user: Optional[Dict] = Depends(get_current_user)
) -> Dict:
    """Get current active user (raises 401 if not authenticated)"""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not user.get('is_active', True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive"
        )
    
    return user


async def get_current_admin_user(
    user: Dict = Depends(get_current_active_user)
) -> Dict:
    """Get current admin user (raises 403 if not admin)"""
    if user.get('role') != 'admin':
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )
    return user


# ==================== Input Sanitization ====================

class InputSanitizer:
    """Sanitize user inputs to prevent XSS and injection attacks"""
    
    # HTML tags to strip
    FORBIDDEN_TAGS = {
        'script', 'iframe', 'object', 'embed', 'form', 
        'input', 'textarea', 'select', 'button'
    }
    
    # Dangerous URL schemes
    FORBIDDEN_SCHEMES = {'javascript:', 'data:', 'vbscript:'}
    
    @staticmethod
    def sanitize_string(value: str, max_length: int = 10000) -> str:
        """
        Sanitize string input.
        
        Args:
            value: Input string
            max_length: Maximum allowed length
        
        Returns:
            Sanitized string
        """
        if not value:
            return ""
        
        # Truncate if too long
        if len(value) > max_length:
            value = value[:max_length]
        
        # Remove null bytes
        value = value.replace('\x00', '')
        
        # Escape HTML to prevent XSS
        value = html.escape(value)
        
        # Normalize whitespace
        value = re.sub(r'\s+', ' ', value)
        
        return value.strip()
    
    @staticmethod
    def sanitize_url(url: str) -> Optional[str]:
        """
        Sanitize URL to prevent XSS and injection.
        
        Args:
            url: URL string
        
        Returns:
            Sanitized URL or None if invalid
        """
        if not url:
            return None
        
        # Truncate
        if len(url) > 2048:
            url = url[:2048]
        
        # Check scheme
        from urllib.parse import urlparse
        parsed = urlparse(url)
        
        if parsed.scheme and parsed.scheme.lower() in InputSanitizer.FORBIDDEN_SCHEMES:
            logger.warning("Forbidden URL scheme detected", url=url)
            return None
        
        # Allow only http/https or no scheme
        if parsed.scheme and parsed.scheme.lower() not in ('http', 'https', ''):
            return None
        
        return url
    
    @staticmethod
    def sanitize_html(value: str) -> str:
        """
        Strip dangerous HTML tags.
        
        Args:
            value: HTML string
        
        Returns:
            Sanitized HTML
        """
        if not value:
            return ""
        
        # Remove forbidden tags
        for tag in InputSanitizer.FORBIDDEN_TAGS:
            value = re.sub(rf'<{tag}[^>]*>.*?</{tag}>', '', value, flags=re.IGNORECASE | re.DOTALL)
            value = re.sub(rf'<{tag}[^>]*>', '', value, flags=re.IGNORECASE)
        
        return value
    
    @staticmethod
    def validate_email(email: str) -> bool:
        """Validate email format"""
        if not email or len(email) > 254:
            return False
        
        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        return bool(re.match(pattern, email))
    
    @staticmethod
    def validate_username(username: str) -> bool:
        """Validate username format"""
        if not username or len(username) < 3 or len(username) > 30:
            return False
        
        pattern = r'^[a-zA-Z][a-zA-Z0-9_]*$'
        return bool(re.match(pattern, username))


# ==================== Rate Limiting Helper ====================

class RateLimitChecker:
    """Rate limiting helper functions"""
    
    @staticmethod
    def check_login_attempts(ip_address: str, max_attempts: int = 5, 
                            window_minutes: int = 15) -> bool:
        """
        Check if IP has exceeded login attempts.
        
        Args:
            ip_address: Client IP
            max_attempts: Maximum allowed attempts
            window_minutes: Time window in minutes
        
        Returns:
            True if rate limited, False otherwise
        """
        window_start = (datetime.utcnow() - timedelta(minutes=window_minutes)).isoformat()
        
        row = sqlite_manager.fetch_one("""
            SELECT COUNT(*) FROM login_attempts
            WHERE ip_address = ? AND attempt_time > ? AND success = 0
        """, (ip_address, window_start))
        
        if row and row[0] >= max_attempts:
            logger.warning("Login rate limit exceeded", ip=ip_address)
            return True
        
        return False
    
    @staticmethod
    def record_login_attempt(ip_address: str, email: str, success: bool):
        """Record login attempt"""
        sqlite_manager.execute("""
            INSERT INTO login_attempts (ip_address, email, attempt_time, success)
            VALUES (?, ?, ?, ?)
        """, (ip_address, email, datetime.utcnow().isoformat(), 1 if success else 0))
        
        # Clean old records
        sqlite_manager.execute("""
            DELETE FROM login_attempts
            WHERE attempt_time < ?
        """, ((datetime.utcnow() - timedelta(days=7)).isoformat(),))


# ==================== Security Headers ====================

def add_security_headers(response: Response) -> Response:
    """Add security headers to response"""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Content-Security-Policy"] = "default-src 'self'"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


# ==================== Audit Logging ====================

def audit_log(user_id: str, action: str, resource: str, 
              details: Optional[Dict] = None, ip_address: Optional[str] = None):
    """
    Log security-relevant action for audit trail.
    
    Args:
        user_id: User ID
        action: Action performed
        resource: Resource affected
        details: Additional details
        ip_address: Client IP
    """
    sqlite_manager.execute("""
        INSERT INTO audit_log 
        (user_id, action, resource, details, ip_address, timestamp)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        user_id,
        action,
        resource,
        str(details) if details else None,
        ip_address,
        datetime.utcnow().isoformat()
    ))
    
    logger.info("Audit log",
               user_id=user_id,
               action=action,
               resource=resource,
               ip=ip_address)


# Initialize security tables on module load
init_users_table()

logger.info("Security hardening module loaded")
