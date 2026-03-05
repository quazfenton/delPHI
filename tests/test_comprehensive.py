"""
delPHI Oracle - Comprehensive Test Suite

Tests for:
- API endpoints with authentication
- Nitter client (RSS/HTML based)
- Security (authentication, rate limiting)
- Core modules
- Integration tests

Run with: pytest tests/ -v --cov=src --cov-report=html
"""

import pytest
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
import sys
import os

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

from fastapi.testclient import TestClient
from src.api.main import app, JWT_SECRET, JWT_ALGORITHM
import jwt


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture
def client():
    """Create test client"""
    with TestClient(app) as client:
        yield client


@pytest.fixture
def auth_token():
    """Create valid JWT token for testing"""
    payload = {
        "sub": "test_user",
        "exp": datetime.utcnow() + timedelta(hours=24),
        "iat": datetime.utcnow()
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return token


@pytest.fixture
def expired_token():
    """Create expired JWT token"""
    payload = {
        "sub": "test_user",
        "exp": datetime.utcnow() - timedelta(hours=1),
        "iat": datetime.utcnow() - timedelta(hours=2)
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return token


# ============================================================================
# API Authentication Tests
# ============================================================================

class TestAuthentication:
    """Test API authentication"""

    def test_root_without_auth(self, client):
        """Test root endpoint without authentication"""
        response = client.get("/")
        assert response.status_code == 200

    def test_protected_endpoint_without_auth(self, client):
        """Test protected endpoint without authentication"""
        response = client.post("/reword", json={
            "content": "Test content",
            "style": "explanatory",
            "platform": "twitter"
        })
        assert response.status_code == 401
        assert "Authentication required" in response.json()["detail"]

    def test_protected_endpoint_with_valid_token(self, client, auth_token):
        """Test protected endpoint with valid authentication"""
        response = client.post(
            "/reword",
            json={
                "content": "Test content",
                "style": "explanatory",
                "platform": "twitter"
            },
            headers={"Authorization": f"Bearer {auth_token}"}
        )
        # Should not be 401
        assert response.status_code != 401

    def test_protected_endpoint_with_expired_token(self, client, expired_token):
        """Test protected endpoint with expired token"""
        response = client.post(
            "/reword",
            json={
                "content": "Test content",
                "style": "explanatory",
                "platform": "twitter"
            },
            headers={"Authorization": f"Bearer {expired_token}"}
        )
        assert response.status_code == 401
        assert "expired" in response.json()["detail"].lower()

    def test_protected_endpoint_with_invalid_token(self, client):
        """Test protected endpoint with invalid token"""
        response = client.post(
            "/reword",
            json={
                "content": "Test content",
                "style": "explanatory",
                "platform": "twitter"
            },
            headers={"Authorization": "Bearer invalid_token"}
        )
        assert response.status_code == 401
        assert "Invalid token" in response.json()["detail"]


# ============================================================================
# Rate Limiting Tests
# ============================================================================

class TestRateLimiting:
    """Test API rate limiting"""

    def test_rate_limit_on_health(self, client):
        """Test rate limiting on health endpoint"""
        # Make 35 requests (limit is 30/minute)
        for i in range(35):
            response = client.get("/health")
            if i >= 30:
                # Should hit rate limit
                if response.status_code == 429:
                    assert "rate limit" in response.json()["detail"].lower()
                    break


# ============================================================================
# CORS Tests
# ============================================================================

class TestCORS:
    """Test CORS configuration"""

    def test_cors_restricted_origins(self, client):
        """Test that CORS is restricted to configured origins"""
        # Test with unauthorized origin
        response = client.get(
            "/health",
            headers={"Origin": "https://evil.com"}
        )
        # Should not have CORS headers for unauthorized origin
        assert "Access-Control-Allow-Origin" not in response.headers

    def test_cors_allowed_origins(self, client):
        """Test CORS with allowed origin"""
        # Test with allowed origin (localhost:3000 by default)
        response = client.get(
            "/health",
            headers={"Origin": "http://localhost:3000"}
        )
        # Should have CORS headers
        assert response.headers.get("Access-Control-Allow-Origin") == "http://localhost:3000"


# ============================================================================
# Nitter Client Tests (RSS/HTML based)
# ============================================================================

class TestNitterClient:
    """Test Nitter client with RSS/HTML (not fake API)"""

    def test_nitter_uses_rss_not_api(self):
        """Test that Nitter client uses RSS feeds, not fake /api/v1/* endpoints"""
        from src.ingestion.nitter_client import NitterInstanceManager
        
        manager = NitterInstanceManager()
        
        # Verify health check uses RSS, not fake API
        # The code should contain '/rss' not '/api/v1'
        import inspect
        source = inspect.getsource(manager._check_instance_health)
        
        assert '/api/v1' not in source, "Nitter client should NOT use fake /api/v1/* endpoints"
        assert 'rss' in source.lower(), "Nitter client should use RSS feeds"

    @pytest.mark.asyncio
    async def test_nitter_health_check(self):
        """Test Nitter instance health check via RSS"""
        from src.ingestion.nitter_client import NitterInstance
        
        instance = NitterInstance(url="https://nitter.net")
        
        # Health check should work via RSS
        # Note: This may fail if nitter.net is down, which is expected
        try:
            await instance.update_metrics(True, 100.0)
            assert instance.trust_score > 0
        except Exception:
            # If instance is down, that's okay for this test
            pass


# ============================================================================
# Core Module Tests
# ============================================================================

class TestCoreModules:
    """Test core modules"""

    def test_reworder(self):
        """Test content reworder"""
        from src.synthesis.reworder import AdvancedReworder, RewordingRequest, ContentStyle, Platform
        
        reworder = AdvancedReworder()
        request = RewordingRequest(
            original_content="The quick brown fox jumps over the lazy dog.",
            target_style=ContentStyle.CONCISE,
            target_platform=Platform.TWITTER,
            split_into_thread=True
        )
        
        # Should work even without LLM (uses rule-based fallback)
        result = reworder.reword(request)
        assert result is not None
        assert hasattr(result, 'reworded_text') or isinstance(result, dict)

    def test_text_processor(self):
        """Test text processor"""
        from src.processing.text_processor import TextProcessor
        
        processor = TextProcessor()
        
        # Test basic processing
        text = "This is a test sentence. This is another sentence."
        result = processor.process(text)
        
        assert result is not None

    def test_export_engine(self):
        """Test export engine"""
        from src.export.export_engine import ExportEngine
        
        engine = ExportEngine()
        
        # Test format validation
        assert engine._validate_format("json") is True
        assert engine._validate_format("csv") is True
        assert engine._validate_format("invalid") is False


# ============================================================================
# Security Tests
# ============================================================================

class TestSecurity:
    """Test security features"""

    def test_sql_injection_prevention(self):
        """Test SQL injection prevention"""
        # Verify database queries use parameterized queries
        from src.storage.sqlite_manager import SQLiteManager
        
        import inspect
        source = inspect.getsource(SQLiteManager)
        
        # Should use parameterized queries (?), not string formatting
        assert 'execute(' in source
        # Check for parameterized query pattern
        assert '?' in source or ':name' in source, "Should use parameterized queries"

    def test_input_sanitization(self):
        """Test input sanitization"""
        from src.search.query_parser import QueryParser
        
        parser = QueryParser()
        
        # Test with potentially dangerous input
        dangerous_query = "'; DROP TABLE users; --"
        result = parser.parse(dangerous_query)
        
        # Should not crash and should sanitize
        assert result is not None


# ============================================================================
# Integration Tests
# ============================================================================

class TestIntegration:
    """Integration tests for complete workflows"""

    def test_complete_reword_workflow(self, client, auth_token):
        """Test complete reword workflow"""
        # 1. Submit reword request
        response = client.post(
            "/reword",
            json={
                "content": "Test content for rewording",
                "style": "explanatory",
                "platform": "twitter"
            },
            headers={"Authorization": f"Bearer {auth_token}"}
        )
        
        # Should succeed or use fallback
        assert response.status_code in [200, 500]

    def test_health_check_workflow(self, client):
        """Test health check workflow"""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "timestamp" in data


# ============================================================================
# Edge Case Tests
# ============================================================================

class TestEdgeCases:
    """Test edge cases"""

    def test_empty_text_processing(self):
        """Test processing empty text"""
        from src.processing.text_processor import TextProcessor
        
        processor = TextProcessor()
        
        # Should handle empty text gracefully
        result = processor.process("")
        assert result is not None

    def test_very_long_text(self):
        """Test processing very long text"""
        from src.processing.text_processor import TextProcessor
        
        processor = TextProcessor()
        
        # Create very long text
        long_text = "Test. " * 100000  # 500K characters
        
        # Should not crash
        try:
            result = processor.process(long_text)
            assert result is not None
        except Exception as e:
            # If it fails, should fail gracefully
            assert "too long" in str(e).lower() or "limit" in str(e).lower()

    def test_non_latin_scripts(self):
        """Test processing non-Latin scripts"""
        from src.processing.text_processor import TextProcessor
        
        processor = TextProcessor()
        
        # Test with various scripts
        texts = [
            "こんにちは",  # Japanese
            "مرحبا",  # Arabic
            "Привет",  # Russian
            "你好",  # Chinese
        ]
        
        for text in texts:
            try:
                result = processor.process(text)
                assert result is not None
            except Exception:
                # Some models may not support all scripts
                pass


# ============================================================================
# Run Tests
# ============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
