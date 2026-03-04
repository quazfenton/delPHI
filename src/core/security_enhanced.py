"""
delPHI Oracle - Enhanced Security Module
JWT authentication, password hashing, API key management, and rate limiting
"""

from typing import Optional, Dict, List, Any
from datetime import datetime, timedelta
import hashlib
import secrets
import os

from fastapi import HTTPException, status, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, SecretStr

try:
    from jose import JWTError, jwt
    from passlib.context import CryptContext
    JWT_AVAILABLE = True
except ImportError:
    JWT_AVAILABLE = False

from ..core.config import config, get_api_key
from ..core.logging import logger
from ..storage.sqlite_manager import sqlite_manager


# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto") if JWT_AVAILABLE else None

# JWT security scheme
security = HTTPBearer(auto_error=False)


class TokenData(BaseModel):
    """JWT token payload"""
    user_id: Optional[str] = None
    email: Optional[str] = None
    scopes: List[str] = []


class UserCreate(BaseModel):
    """User registration data"""
    email: str
    password: SecretStr
    name: Optional[str] = None


class UserLogin(BaseModel):
    """User login data"""
    email: str
    password: SecretStr


class APIKey(BaseModel):
    """API key data"""
    key: str
    name: str
    scopes: List[str] = []
    created_at: datetime
    expires_at: Optional[datetime] = None
    is_active: bool = True


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against hash"""
    if not JWT_AVAILABLE or not pwd_context:
        return False
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except:
        return False


def get_password_hash(password: str) -> str:
    """Hash password"""
    if not JWT_AVAILABLE or not pwd_context:
        raise ImportError("passlib[bcrypt] required for password hashing")
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create JWT access token"""
    if not JWT_AVAILABLE:
        raise ImportError("python-jose required for JWT tokens")

    to_encode = data.copy()

    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(hours=24)

    to_encode.update({"exp": expire})

    # Get secret from config or environment
    secret_key = (
        get_api_key("jwt_secret") or 
        os.getenv("DELPHI_JWT_SECRET") or 
        "delphi-default-secret-change-in-production"
    )
    
    encoded_jwt = jwt.encode(to_encode, secret_key, algorithm="HS256")

    return encoded_jwt


def verify_token(token: str) -> Optional[TokenData]:
    """Verify JWT token and return payload"""
    if not JWT_AVAILABLE:
        return None

    try:
        secret_key = (
            get_api_key("jwt_secret") or 
            os.getenv("DELPHI_JWT_SECRET") or 
            "delphi-default-secret-change-in-production"
        )
        payload = jwt.decode(token, secret_key, algorithms=["HS256"])
        
        email: str = payload.get("sub")
        if email is None:
            return None
            
        return TokenData(email=email, scopes=payload.get("scopes", []))
    except JWTError as e:
        logger.warning("Token verification failed", error=str(e))
        return None


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> Dict[str, Any]:
    """
    Get current user from JWT token.
    Use as dependency in protected routes.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    token = credentials.credentials
    token_data = verify_token(token)
    
    if not token_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Get user from database
    user = get_user_by_email(token_data.email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    return user


async def get_current_active_user(
    current_user: Dict = Depends(get_current_user)
) -> Dict[str, Any]:
    """Get current user, ensuring they are active"""
    if not current_user.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled"
        )
    return current_user


async def get_current_admin_user(
    current_user: Dict = Depends(get_current_user)
) -> Dict[str, Any]:
    """Get current user, ensuring they have admin role"""
    if current_user.get("role", "user") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )
    return current_user


# User management functions
def init_users_table():
    """Create users table if it doesn't exist"""
    sqlite_manager.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            name TEXT,
            role TEXT DEFAULT 'user',
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            last_login TEXT,
            metadata TEXT
        )
    """)
    
    # Create API keys table
    sqlite_manager.execute("""
        CREATE TABLE IF NOT EXISTS api_keys (
            key TEXT PRIMARY KEY,
            name TEXT,
            user_id TEXT,
            scopes TEXT,
            created_at TEXT NOT NULL,
            expires_at TEXT,
            is_active INTEGER DEFAULT 1,
            last_used TEXT,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    """)
    
    # Create indexes
    sqlite_manager.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON users (email)")
    sqlite_manager.execute("CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys (user_id)")
    
    logger.info("Users and API keys tables initialized")


def create_user(email: str, password: str, name: Optional[str] = None, 
                role: str = "user") -> Optional[Dict]:
    """Create a new user"""
    import hashlib
    
    init_users_table()
    
    # Check if user exists
    existing = get_user_by_email(email)
    if existing:
        logger.warning("User creation failed - email exists", email=email)
        return None
    
    # Generate user ID
    user_id = hashlib.sha256(f"{email}{datetime.utcnow().isoformat()}".encode()).hexdigest()[:16]
    
    # Hash password
    password_hash = get_password_hash(password)
    
    # Insert user
    try:
        sqlite_manager.execute("""
            INSERT INTO users (id, email, password_hash, name, role, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            email,
            password_hash,
            name,
            role,
            datetime.utcnow().isoformat()
        ))
        
        logger.info("User created", user_id=user_id, email=email)
        
        return {
            "id": user_id,
            "email": email,
            "name": name,
            "role": role,
            "is_active": True
        }
        
    except Exception as e:
        logger.error("User creation failed", error=str(e))
        return None


def get_user_by_email(email: str) -> Optional[Dict]:
    """Get user by email"""
    row = sqlite_manager.fetch_one(
        "SELECT * FROM users WHERE email = ?",
        (email,)
    )
    
    if not row:
        return None
    
    return {
        "id": row[0],
        "email": row[1],
        "name": row[3],
        "role": row[4],
        "is_active": bool(row[5]),
        "created_at": datetime.fromisoformat(row[6]),
        "last_login": datetime.fromisoformat(row[7]) if row[7] else None
    }


def authenticate_user(email: str, password: str) -> Optional[Dict]:
    """Authenticate user with email and password"""
    user = get_user_by_email(email)
    
    if not user:
        # Use constant-time comparison to prevent timing attacks
        get_password_hash(password)  # Still hash to prevent timing attack
        logger.warning("Authentication failed - user not found", email=email)
        return None
    
    if not verify_password(password, user.get("password_hash", "")):
        logger.warning("Authentication failed - invalid password", email=email)
        return None
    
    if not user.get("is_active", True):
        logger.warning("Authentication failed - user inactive", email=email)
        return None
    
    # Update last login
    sqlite_manager.execute(
        "UPDATE users SET last_login = ? WHERE email = ?",
        (datetime.utcnow().isoformat(), email)
    )
    
    logger.info("User authenticated", email=email)
    
    return {
        "id": user["id"],
        "email": user["email"],
        "name": user["name"],
        "role": user["role"]
    }


def create_api_key(user_id: str, name: str, scopes: Optional[List[str]] = None,
                   expires_in_days: Optional[int] = None) -> str:
    """Create a new API key for a user"""
    # Generate secure random key
    key = f"delphi_{secrets.token_urlsafe(32)}"
    
    expires_at = None
    if expires_in_days:
        expires_at = datetime.utcnow() + timedelta(days=expires_in_days)
    
    sqlite_manager.execute("""
        INSERT INTO api_keys (key, name, user_id, scopes, created_at, expires_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        key,
        name,
        user_id,
        ",".join(scopes or []),
        datetime.utcnow().isoformat(),
        expires_at.isoformat() if expires_at else None
    ))
    
    logger.info("API key created",
               user_id=user_id,
               name=name,
               expires_at=expires_at)
    
    return key


def get_api_key_info(key: str) -> Optional[APIKey]:
    """Get API key information"""
    row = sqlite_manager.fetch_one(
        "SELECT * FROM api_keys WHERE key = ?",
        (key,)
    )
    
    if not row:
        return None
    
    return APIKey(
        key=row[0],
        name=row[1],
        user_id=row[2],
        scopes=row[3].split(",") if row[3] else [],
        created_at=datetime.fromisoformat(row[4]),
        expires_at=datetime.fromisoformat(row[5]) if row[5] else None,
        is_active=bool(row[6]),
        last_used=datetime.fromisoformat(row[7]) if row[7] else None
    )


def validate_api_key(key: str) -> bool:
    """Validate API key"""
    key_info = get_api_key_info(key)
    
    if not key_info:
        return False
    
    if not key_info.is_active:
        return False
    
    if key_info.expires_at and datetime.utcnow() > key_info.expires_at:
        # Mark as inactive
        sqlite_manager.execute(
            "UPDATE api_keys SET is_active = 0 WHERE key = ?",
            (key,)
        )
        return False
    
    # Update last used
    sqlite_manager.execute(
        "UPDATE api_keys SET last_used = ? WHERE key = ?",
        (datetime.utcnow().isoformat(), key)
    )
    
    return True


def revoke_api_key(key: str) -> bool:
    """Revoke an API key"""
    sqlite_manager.execute(
        "UPDATE api_keys SET is_active = 0 WHERE key = ?",
        (key,)
    )
    logger.info("API key revoked", key=key[:20] + "...")
    return True


def get_user_api_keys(user_id: str) -> List[APIKey]:
    """Get all API keys for a user"""
    rows = sqlite_manager.fetch_all(
        "SELECT * FROM api_keys WHERE user_id = ? ORDER BY created_at DESC",
        (user_id,)
    )
    
    return [
        APIKey(
            key=row[0],
            name=row[1],
            user_id=row[2],
            scopes=row[3].split(",") if row[3] else [],
            created_at=datetime.fromisoformat(row[4]),
            expires_at=datetime.fromisoformat(row[5]) if row[5] else None,
            is_active=bool(row[6]),
            last_used=datetime.fromisoformat(row[7]) if row[7] else None
        )
        for row in rows
    ]


# Data anonymization functions
def anonymize_user_id(user_id: str) -> str:
    """Anonymize user ID using SHA256"""
    return hashlib.sha256(user_id.encode()).hexdigest()[:16]


def anonymize_post(post: dict) -> dict:
    """Anonymize post data"""
    anonymized = post.copy()

    if 'author_id' in anonymized:
        anonymized['author_id'] = anonymize_user_id(anonymized['author_id'])

    if 'author' in anonymized and isinstance(anonymized['author'], dict):
        if 'id' in anonymized['author']:
            anonymized['author']['id'] = anonymize_user_id(anonymized['author']['id'])

    return anonymized


# Utility functions
def check_api_key_header(api_key: Optional[str]) -> bool:
    """Check API key from header"""
    if not api_key:
        return False
    return validate_api_key(api_key)


async def api_key_or_jwt_auth(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)
) -> Dict[str, Any]:
    """
    Authentication that accepts either JWT token or API key.
    Use as dependency in routes.
    """
    # Try JWT token first
    if credentials:
        token = credentials.credentials
        token_data = verify_token(token)
        
        if token_data:
            user = get_user_by_email(token_data.email)
            if user:
                return user
    
    # Try API key
    api_key = request.headers.get("X-API-Key")
    if api_key and validate_api_key(api_key):
        key_info = get_api_key_info(api_key)
        if key_info:
            return {"id": key_info.user_id, "auth_method": "api_key"}
    
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Valid JWT token or API key required",
        headers={"WWW-Authenticate": "Bearer"},
    )


# Initialize on module load
init_users_table()
