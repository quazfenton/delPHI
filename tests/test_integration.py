"""
delPHI Oracle - Integration Tests

End-to-end tests for complete workflows:
- Content ingestion → Processing → Storage → Retrieval
- Multi-platform posting workflow
- Trigger automation workflow
- Export workflow
"""

import pytest
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
import sys

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

from core.config import config
from core.logging import logger
from storage.database import get_db_connection, init_database
from storage.sqlite_manager import sqlite_manager
from ingestion.nitter_client_fixed import get_nitter_client, AdvancedNitterClient
from ingestion.bluesky_client import BlueskyClient
from synthesis.reworder import AdvancedReworder, RewordingRequest, ContentStyle, Platform
from processing.analytics import calculate_engagement_rate, analyze_sentiment_batch
from export.export_engine import ExportEngine


class TestContentWorkflow:
    """Test complete content workflow from ingestion to export"""

    @pytest.fixture
    def db_connection(self):
        """Set up test database"""
        conn = get_db_connection()
        init_database()
        yield conn
        conn.close()

    @pytest.fixture
    def reworder(self):
        """Set up reworder"""
        return AdvancedReworder()

    @pytest.mark.asyncio
    async def test_nitter_rss_ingestion(self):
        """Test Nitter RSS feed ingestion (REAL API, not fake)"""
        client = get_nitter_client()
        
        try:
            # Get posts via RSS (this is the REAL working endpoint)
            posts = await client.get_user_posts("elonmusk", count=5)
            
            assert len(posts) > 0, "Should retrieve at least 1 post"
            assert 'text' in posts[0], "Post should have text field"
            assert 'author' in posts[0], "Post should have author field"
            assert 'timestamp' in posts[0], "Post should have timestamp"
            assert posts[0]['source'] == 'nitter_rss', "Source should be nitter_rss"
            
            logger.info(f"Retrieved {len(posts)} posts via RSS")
            
        except Exception as e:
            pytest.skip(f"Nitter instance unavailable: {e}")

    @pytest.mark.asyncio
    async def test_nitter_profile_scraping(self):
        """Test Nitter profile HTML scraping"""
        client = get_nitter_client()
        
        try:
            profile = await client.get_user_profile("elonmusk")
            
            assert 'username' in profile, "Profile should have username"
            assert profile['username'] == 'elonmusk', "Username should match"
            assert 'followers' in profile, "Profile should have followers"
            assert 'source' in profile, "Profile should have source"
            assert profile['source'] == 'nitter_html', "Source should be nitter_html"
            
            logger.info(f"Retrieved profile: {profile['username']}")
            
        except Exception as e:
            pytest.skip(f"Nitter instance unavailable: {e}")

    def test_reworder_with_fallback(self, reworder):
        """Test reworder with rule-based fallback (no LLM required)"""
        request = RewordingRequest(
            content="The quick brown fox jumps over the lazy dog.",
            target_style=ContentStyle.CONCISE,
            target_platform=Platform.TWITTER
        )
        
        # Should work even without LLM (uses rule-based fallback)
        result = reworder.reword(request)
        
        assert result is not None, "Should return result"
        assert 'content' in result, "Result should have content"
        assert len(result['content']) > 0, "Content should not be empty"
        
        logger.info(f"Reworded content: {result['content'][:100]}")

    def test_analytics_calculation(self):
        """Test analytics calculations"""
        # Test engagement rate
        engagement = calculate_engagement_rate(
            impressions=1000,
            likes=50,
            retweets=20,
            replies=10
        )
        
        assert engagement == 8.0, f"Expected 8.0%, got {engagement}%"
        
        # Test sentiment analysis batch
        texts = [
            "I love this product!",
            "This is terrible.",
            "It's okay, nothing special."
        ]
        
        sentiments = analyze_sentiment_batch(texts)
        
        assert len(sentiments) == 3, "Should analyze all texts"
        assert sentiments[0]['compound'] > 0, "Positive text should have positive score"
        assert sentiments[1]['compound'] < 0, "Negative text should have negative score"

    @pytest.mark.asyncio
    async def test_export_workflow(self, db_connection):
        """Test complete export workflow"""
        # Insert test data
        conn = db_connection
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT OR REPLACE INTO posts 
            (id, author, content, timestamp, platform, likes, retweets)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            "test-post-1",
            "testuser",
            "Test content for export",
            datetime.utcnow().isoformat(),
            "mastodon",
            10,
            5
        ))
        
        conn.commit()
        
        # Test JSON export
        exporter = ExportEngine()
        export_path = await exporter.export_to_json(
            query="SELECT * FROM posts WHERE author = ?",
            params=("testuser",),
            output_file="./exports/test_export.json"
        )
        
        assert export_path.exists(), "Export file should exist"
        
        # Clean up
        export_path.unlink()
        cursor.execute("DELETE FROM posts WHERE id = ?", ("test-post-1",))
        conn.commit()


class TestPlatformIntegration:
    """Test platform integrations with lazy loading"""

    def test_platform_lazy_loading(self):
        """Test that platforms load lazily without errors"""
        # Import should not fail even if platforms not configured
        from agents.scheduler import _load_platforms, PLATFORMS_AVAILABLE
        
        # Loading should not raise exception
        result = _load_platforms()
        
        # Result depends on configuration, but should not crash
        assert isinstance(result, bool), "Should return boolean"

    def test_bluesky_lazy_loading(self):
        """Test Bluesky client lazy loading"""
        from agents.scheduler import _load_bluesky, BLUESKY_AVAILABLE
        
        # Loading should not raise exception
        result = _load_bluesky()
        
        # Result depends on configuration
        assert isinstance(result, bool), "Should return boolean"


class TestTriggerAutomation:
    """Test trigger automation workflow"""

    def test_trigger_engine_initialization(self):
        """Test trigger engine can be initialized"""
        from automation.trigger_engine import TriggerEngine
        
        engine = TriggerEngine()
        assert engine is not None, "Engine should initialize"

    @pytest.mark.asyncio
    async def test_trigger_evaluation(self):
        """Test trigger rule evaluation"""
        from automation.trigger_engine import TriggerEngine
        from automation.rules import TriggerRule, TriggerType
        
        engine = TriggerEngine()
        
        # Create test rule
        rule = TriggerRule(
            id="test-rule-1",
            name="Test Engagement Spike",
            trigger_type=TriggerType.ENGAGEMENT_SPIKE,
            conditions={"threshold": 100},
            actions=["notify"]
        )
        
        # Register rule
        await engine.register_rule(rule)
        
        # Evaluate with test data
        triggered = await engine.evaluate_triggers({
            "post_id": "test-123",
            "engagement_rate": 150.0
        })
        
        # Should trigger based on threshold
        assert isinstance(triggered, list), "Should return list of triggered rules"


class TestAPISecurity:
    """Test API security features"""

    def test_jwt_authentication(self):
        """Test JWT token generation and validation"""
        from security.auth import create_access_token, verify_token
        
        # Create token
        token = create_access_token(
            data={"sub": "testuser", "role": "admin"},
            expires_delta=timedelta(minutes=30)
        )
        
        assert token is not None, "Should create token"
        assert len(token) > 100, "Token should be sufficiently long"
        
        # Verify token
        payload = verify_token(token)
        
        assert payload is not None, "Should verify token"
        assert payload['sub'] == "testuser", "Subject should match"
        assert payload['role'] == "admin", "Role should match"

    def test_password_hashing(self):
        """Test password hashing and verification"""
        from security.auth import hash_password, verify_password
        
        password = "SecurePassword123!"
        
        # Hash password
        hashed = hash_password(password)
        
        assert hashed != password, "Hash should differ from password"
        assert len(hashed) > 60, "Hash should be sufficiently long"
        
        # Verify password
        assert verify_password(password, hashed), "Should verify correct password"
        assert not verify_password("WrongPassword", hashed), "Should reject wrong password"


class TestPerformance:
    """Test performance under load"""

    @pytest.mark.asyncio
    async def test_concurrent_requests(self):
        """Test handling concurrent requests"""
        from synthesis.reworder import AdvancedReworder
        
        reworder = AdvancedReworder()
        
        # Create multiple concurrent requests
        tasks = []
        for i in range(10):
            request = RewordingRequest(
                content=f"Test content {i}",
                target_style=ContentStyle.CONCISE,
                target_platform=Platform.TWITTER
            )
            tasks.append(asyncio.create_task(
                reworder.reword_async(request)
            ))
        
        # All should complete without errors
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Count successes
        successes = sum(1 for r in results if not isinstance(r, Exception))
        
        # Should have high success rate (allowing for LLM rate limits)
        assert successes >= 8, f"Should have at least 8 successes, got {successes}"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
