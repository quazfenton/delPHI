"""
delPHI Oracle - Security Tests
Comprehensive tests for authentication, authorization, and security features
"""

import pytest
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).parent.parent))


# ==================== Password Hashing Tests ====================

class TestPasswordHashing:
    """Test password hashing functionality"""

    def test_password_hash_creation(self):
        """Test password hash generation"""
        from src.core.security_hardened import get_password_hash

        password = "SecurePassword123!"
        hashed = get_password_hash(password)

        assert hashed != password
        assert len(hashed) > 50
        assert hashed.startswith('$2')  # bcrypt prefix

    def test_password_verification_success(self):
        """Test successful password verification"""
        from src.core.security_hardened import get_password_hash, verify_password

        password = "SecurePassword123!"
        hashed = get_password_hash(password)

        assert verify_password(password, hashed) is True

    def test_password_verification_failure(self):
        """Test failed password verification"""
        from src.core.security_hardened import get_password_hash, verify_password

        password = "SecurePassword123!"
        hashed = get_password_hash(password)

        assert verify_password("WrongPassword", hashed) is False

    def test_password_hash_uniqueness(self):
        """Test that same password produces different hashes"""
        from src.core.security_hardened import get_password_hash

        password = "SamePassword"
        hash1 = get_password_hash(password)
        hash2 = get_password_hash(password)

        # bcrypt uses random salt, so hashes should differ
        assert hash1 != hash2


# ==================== JWT Token Tests ====================

class TestJWTAuthentication:
    """Test JWT token functionality"""

    def test_token_creation(self):
        """Test JWT token creation"""
        from src.core.security_hardened import create_access_token

        token = create_access_token(
            data={"sub": "user123", "email": "test@example.com"}
        )

        assert token is not None
        assert len(token) > 50
        assert token.count('.') == 2  # JWT has 3 parts

    def test_token_verification_success(self):
        """Test successful token verification"""
        from src.core.security_hardened import create_access_token, verify_token

        token = create_access_token(
            data={
                "sub": "user123",
                "email": "test@example.com",
                "role": "user"
            }
        )

        payload = verify_token(token)

        assert payload is not None
        assert payload.user_id == "user123"
        assert payload.email == "test@example.com"

    def test_token_verification_expired(self):
        """Test expired token verification"""
        from src.core.security_hardened import create_access_token, verify_token
        from datetime import timedelta

        # Create token that expires immediately
        token = create_access_token(
            data={"sub": "user123", "email": "test@example.com"},
            expires_delta=timedelta(seconds=-1)  # Already expired
        )

        payload = verify_token(token)
        assert payload is None  # Expired tokens should return None

    def test_token_missing_required_fields(self):
        """Test token creation without required fields"""
        from src.core.security_hardened import create_access_token

        with pytest.raises(ValueError, match="sub"):
            create_access_token(data={"email": "test@example.com"})  # Missing 'sub'

    def test_token_payload_structure(self):
        """Test token payload structure"""
        from src.core.security_hardened import create_access_token, verify_token
        import jwt

        token = create_access_token(
            data={
                "sub": "user123",
                "email": "test@example.com",
                "role": "admin"
            }
        )

        # Decode without verification to check structure
        payload = jwt.decode(token, options={"verify_signature": False})

        assert 'exp' in payload
        assert 'iat' in payload
        assert payload['sub'] == "user123"
        assert payload['email'] == "test@example.com"


# ==================== API Key Tests ====================

class TestAPIKeyManagement:
    """Test API key functionality"""

    def test_api_key_generation(self):
        """Test API key generation"""
        from src.core.security_hardened import generate_api_key

        key = generate_api_key()

        assert key.startswith("delphi_")
        assert len(key) > 40

    def test_api_key_hashing(self):
        """Test API key hashing"""
        from src.core.security_hardened import hash_api_key

        key = "delphi_test_key"
        hashed = hash_api_key(key)

        assert hashed != key
        assert len(hashed) == 64  # SHA256 produces 64 char hex

    def test_api_key_hash_consistency(self):
        """Test API key hash consistency"""
        from src.core.security_hardened import hash_api_key

        key = "delphi_test_key"
        hash1 = hash_api_key(key)
        hash2 = hash_api_key(key)

        assert hash1 == hash2  # Same key should produce same hash


# ==================== User Management Tests ====================

class TestUserManagement:
    """Test user management functionality"""

    def test_user_creation(self):
        """Test user creation"""
        from src.core.security_hardened import create_user, init_users_table
        import uuid

        init_users_table()

        email = f"test_{uuid.uuid4().hex[:8]}@example.com"
        user = create_user(email=email, password="SecurePass123!", name="Test User")

        assert user is not None
        assert user['email'] == email
        assert user['name'] == "Test User"
        assert 'id' in user

    def test_user_creation_duplicate_email(self):
        """Test duplicate email rejection"""
        from src.core.security_hardened import create_user
        import uuid

        email = f"test_{uuid.uuid4().hex[:8]}@example.com"

        # Create first user
        create_user(email=email, password="SecurePass123!")

        # Try to create duplicate
        user2 = create_user(email=email, password="AnotherPass123!")

        assert user2 is None  # Should return None for duplicate

    def test_user_authentication_success(self):
        """Test successful user authentication"""
        from src.core.security_hardened import create_user, authenticate_user
        import uuid

        email = f"test_{uuid.uuid4().hex[:8]}@example.com"
        password = "SecurePass123!"

        create_user(email=email, password=password)
        user = authenticate_user(email, password)

        assert user is not None
        assert user['email'] == email

    def test_user_authentication_failure_wrong_password(self):
        """Test authentication failure with wrong password"""
        from src.core.security_hardened import create_user, authenticate_user
        import uuid

        email = f"test_{uuid.uuid4().hex[:8]}@example.com"

        create_user(email=email, password="SecurePass123!")
        user = authenticate_user(email, "WrongPassword")

        assert user is None

    def test_user_authentication_failure_nonexistent(self):
        """Test authentication failure for nonexistent user"""
        from src.core.security_hardened import authenticate_user

        user = authenticate_user("nonexistent@example.com", "Password123")

        assert user is None

    def test_get_user_by_id(self):
        """Test getting user by ID"""
        from src.core.security_hardened import create_user, get_user_by_id
        import uuid

        email = f"test_{uuid.uuid4().hex[:8]}@example.com"
        user = create_user(email=email, password="SecurePass123!")

        retrieved = get_user_by_id(user['id'])

        assert retrieved is not None
        assert retrieved['email'] == email


# ==================== Input Sanitization Tests ====================

class TestInputSanitization:
    """Test input sanitization functionality"""

    def test_sanitize_string_basic(self):
        """Test basic string sanitization"""
        from src.core.security_hardened import InputSanitizer

        result = InputSanitizer.sanitize_string("  Hello World  ")

        assert result == "Hello World"

    def test_sanitize_string_truncation(self):
        """Test string truncation"""
        from src.core.security_hardened import InputSanitizer

        long_string = "x" * 100
        result = InputSanitizer.sanitize_string(long_string, max_length=10)

        assert len(result) == 10

    def test_sanitize_string_xss_prevention(self):
        """Test XSS prevention"""
        from src.core.security_hardened import InputSanitizer

        malicious = "<script>alert('XSS')</script>"
        result = InputSanitizer.sanitize_string(malicious)

        assert "<script>" not in result
        assert "&lt;script&gt;" in result  # HTML escaped

    def test_sanitize_string_null_byte_removal(self):
        """Test null byte removal"""
        from src.core.security_hardened import InputSanitizer

        result = InputSanitizer.sanitize_string("Hello\x00World")

        assert "\x00" not in result

    def test_sanitize_url_valid(self):
        """Test valid URL sanitization"""
        from src.core.security_hardened import InputSanitizer

        result = InputSanitizer.sanitize_url("https://example.com/path")

        assert result == "https://example.com/path"

    def test_sanitize_url_forbidden_scheme(self):
        """Test forbidden URL scheme rejection"""
        from src.core.security_hardened import InputSanitizer

        result = InputSanitizer.sanitize_url("javascript:alert('XSS')")

        assert result is None

    def test_sanitize_url_data_scheme(self):
        """Test data URL scheme rejection"""
        from src.core.security_hardened import InputSanitizer

        result = InputSanitizer.sanitize_url("data:text/html,<script>alert('XSS')</script>")

        assert result is None

    def test_validate_email_valid(self):
        """Test valid email validation"""
        from src.core.security_hardened import InputSanitizer

        assert InputSanitizer.validate_email("test@example.com") is True
        assert InputSanitizer.validate_email("user.name+tag@domain.co.uk") is True

    def test_validate_email_invalid(self):
        """Test invalid email validation"""
        from src.core.security_hardened import InputSanitizer

        assert InputSanitizer.validate_email("invalid") is False
        assert InputSanitizer.validate_email("@example.com") is False
        assert InputSanitizer.validate_email("user@") is False
        assert InputSanitizer.validate_email("") is False

    def test_validate_username_valid(self):
        """Test valid username validation"""
        from src.core.security_hardened import InputSanitizer

        assert InputSanitizer.validate_username("john_doe") is True
        assert InputSanitizer.validate_username("User123") is True

    def test_validate_username_invalid(self):
        """Test invalid username validation"""
        from src.core.security_hardened import InputSanitizer

        assert InputSanitizer.validate_username("ab") is False  # Too short
        assert InputSanitizer.validate_username("a" * 31) is False  # Too long
        assert InputSanitizer.validate_username("123user") is False  # Starts with number
        assert InputSanitizer.validate_username("user@name") is False  # Invalid char


# ==================== Rate Limiting Tests ====================

class TestRateLimiting:
    """Test rate limiting functionality"""

    def test_login_attempt_tracking(self):
        """Test login attempt tracking"""
        from src.core.security_hardened import RateLimitChecker

        ip = "192.168.1.100"

        # Record some failed attempts
        for i in range(3):
            RateLimitChecker.record_login_attempt(ip, "test@example.com", False)

        # Should not be rate limited yet (default is 5 attempts)
        assert RateLimitChecker.check_login_attempts(ip) is False

    def test_login_rate_limit_exceeded(self):
        """Test login rate limit exceeded"""
        from src.core.security_hardened import RateLimitChecker

        ip = "192.168.1.101"

        # Record 5 failed attempts
        for i in range(5):
            RateLimitChecker.record_login_attempt(ip, "test@example.com", False)

        # Should be rate limited
        assert RateLimitChecker.check_login_attempts(ip, max_attempts=5) is True

    def test_rate_limit_by_user(self):
        """Test per-user rate limiting"""
        from src.api.main_hardened import check_rate_limit

        user_id = "test_user_123"

        # Make some requests
        for i in range(5):
            check_rate_limit(user_id, limit=10, window=60)

        # Should not be limited yet
        assert check_rate_limit(user_id, limit=10, window=60) is False

        # Make more requests to hit limit
        for i in range(5):
            check_rate_limit(user_id, limit=10, window=60)

        # Should be limited now
        assert check_rate_limit(user_id, limit=10, window=60) is True


# ==================== Security Headers Tests ====================

class TestSecurityHeaders:
    """Test security headers"""

    def test_add_security_headers(self):
        """Test security headers are added"""
        from src.core.security_hardened import add_security_headers
        from fastapi.responses import Response

        response = Response(content="test")
        response = add_security_headers(response)

        assert response.headers.get("X-Content-Type-Options") == "nosniff"
        assert response.headers.get("X-Frame-Options") == "DENY"
        assert response.headers.get("X-XSS-Protection") == "1; mode=block"
        assert "Strict-Transport-Security" in response.headers
        assert "Content-Security-Policy" in response.headers


# ==================== API Endpoint Tests (Security) ====================

class TestSecureAPIEndpoints:
    """Test secure API endpoints"""

    @pytest.mark.asyncio
    async def test_health_endpoint_no_auth(self):
        """Test health endpoint requires no auth"""
        from fastapi.testclient import TestClient
        from src.api.main_hardened import app

        client = TestClient(app)
        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["status"] == "healthy"

    @pytest.mark.asyncio
    async def test_protected_endpoint_requires_auth(self):
        """Test protected endpoint requires authentication"""
        from fastapi.testclient import TestClient
        from src.api.main_hardened import app

        client = TestClient(app)
        response = client.get("/auth/me")

        assert response.status_code == 403  # Forbidden without auth

    @pytest.mark.asyncio
    async def test_registration_validation(self):
        """Test user registration validation"""
        from fastapi.testclient import TestClient
        from src.api.main_hardened import app

        client = TestClient(app)

        # Test invalid email
        response = client.post("/auth/register", json={
            "email": "invalid-email",
            "password": "SecurePass123!"
        })

        assert response.status_code == 422  # Validation error

        # Test weak password
        response = client.post("/auth/register", json={
            "email": "test@example.com",
            "password": "weak"
        })

        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_input_validation_on_search(self):
        """Test input validation on search endpoint"""
        from fastapi.testclient import TestClient
        from src.api.main_hardened import app

        client = TestClient(app)

        # Test empty query
        response = client.get("/search?q=")

        assert response.status_code == 422  # Validation error

        # Test very long query (should be truncated/rejected)
        long_query = "x" * 1000
        response = client.get(f"/search?q={long_query}")

        assert response.status_code == 422  # Exceeds max_length


# ==================== Run Tests ====================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--cov=src/core", "--cov-report=html"])
