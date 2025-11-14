"""
delPHI Oracle - Security Module
JWT authentication and data anonymization
"""

from typing import Optional
from datetime import datetime, timedelta
import hashlib

try:
    from jose import JWTError, jwt
    from passlib.context import CryptContext
    JWT_AVAILABLE = True
except ImportError:
    JWT_AVAILABLE = False

from .config import config, get_api_key
from .logging import logger


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto") if JWT_AVAILABLE else None


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against hash"""
    if not JWT_AVAILABLE:
        return False
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Hash password"""
    if not JWT_AVAILABLE:
        raise ImportError("python-jose and passlib required for authentication")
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
    
    secret_key = get_api_key("jwt_secret") or "default-secret-change-in-production"
    encoded_jwt = jwt.encode(to_encode, secret_key, algorithm="HS256")
    
    return encoded_jwt


def verify_token(token: str) -> Optional[dict]:
    """Verify JWT token"""
    if not JWT_AVAILABLE:
        return None
    
    try:
        secret_key = get_api_key("jwt_secret") or "default-secret-change-in-production"
        payload = jwt.decode(token, secret_key, algorithms=["HS256"])
        return payload
    except JWTError as e:
        logger.warning("Token verification failed", error=str(e))
        return None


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


def check_api_key(api_key: str) -> bool:
    """Check if API key is valid"""
    valid_keys = config.get('api', {}).get('api_keys', [])
    return api_key in valid_keys if valid_keys else True
