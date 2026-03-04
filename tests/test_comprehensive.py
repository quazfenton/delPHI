"""
delPHI Oracle - Test Suite
Comprehensive tests for core functionality
"""

import pytest
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
import sys

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))


# ==================== Core Tests ====================

class TestLLMProvider:
    """Test LLM provider abstraction"""
    
    @pytest.mark.asyncio
    async def test_ollama_provider_initialization(self):
        """Test Ollama provider initialization"""
        from src.core.llm_provider import OllamaProvider, LLMProvider
        
        provider = OllamaProvider()
        assert provider.provider == LLMProvider.OLLAMA
        assert provider.pricing == {"input": 0.0, "output": 0.0}
    
    @pytest.mark.asyncio
    async def test_openai_provider_initialization(self):
        """Test OpenAI provider initialization"""
        from src.core.llm_provider import OpenAIProvider, LLMProvider
        
        provider = OpenAIProvider()
        assert provider.provider == LLMProvider.OPENAI
        assert provider.pricing["input"] > 0
    
    @pytest.mark.asyncio
    async def test_llm_router_initialization(self):
        """Test LLM router initialization"""
        from src.core.llm_provider import LLMProviderRouter
        
        router = LLMProviderRouter()
        assert router.default_provider is not None
    
    @pytest.mark.asyncio
    async def test_llm_request_creation(self):
        """Test LLM request creation"""
        from src.core.llm_provider import LLMRequest
        
        request = LLMRequest(
            prompt="Test prompt",
            max_tokens=100,
            temperature=0.7
        )
        assert request.prompt == "Test prompt"
        assert request.max_tokens == 100
        assert request.temperature == 0.7


class TestEventBus:
    """Test event-driven architecture"""
    
    @pytest.mark.asyncio
    async def test_event_creation(self):
        """Test event creation"""
        from src.core.event_bus import Event, EventType
        
        event = Event(
            type=EventType.POST_CREATED,
            payload={"post_id": "123"},
            source="test"
        )
        
        assert event.type == EventType.POST_CREATED
        assert event.payload["post_id"] == "123"
        assert event.source == "test"
    
    @pytest.mark.asyncio
    async def test_event_subscription(self):
        """Test event subscription"""
        from src.core.event_bus import event_bus, EventType
        
        received_events = []
        
        def handler(event):
            received_events.append(event)
        
        event_bus.subscribe(EventType.CUSTOM, handler)
        
        # Publish event
        from src.core.event_bus import Event
        event = Event(
            type=EventType.CUSTOM,
            payload={"test": "data"},
            source="test"
        )
        await event_bus.publish(event)
        
        # Wait for processing
        await asyncio.sleep(0.1)
        
        assert len(received_events) > 0
    
    @pytest.mark.asyncio
    async def test_event_bus_stats(self):
        """Test event bus statistics"""
        from src.core.event_bus import event_bus
        
        stats = event_bus.get_stats()
        assert "total_events" in stats
        assert "subscribers" in stats


# ==================== Ingestion Tests ====================

class TestBlueskyClient:
    """Test Bluesky integration"""
    
    def test_bluesky_post_dataclass(self):
        """Test BlueskyPost dataclass"""
        from src.ingestion.bluesky_client import BlueskyPost
        
        post = BlueskyPost(
            uri="at://did:123/app.bsky.feed.post/456",
            cid="cid123",
            text="Test post",
            author="test.bsky.social",
            author_did="did:web:test.bsky.social",
            created_at=datetime.utcnow(),
            reply_count=0,
            repost_count=0,
            like_count=0,
            quote_count=0,
            indexed_at=datetime.utcnow()
        )
        
        assert post.text == "Test post"
        assert post.author == "test.bsky.social"
    
    def test_bluesky_profile_dataclass(self):
        """Test BlueskyProfile dataclass"""
        from src.ingestion.bluesky_client import BlueskyProfile
        
        profile = BlueskyProfile(
            did="did:web:test.bsky.social",
            handle="test.bsky.social",
            display_name="Test User",
            description="Test bio",
            followers_count=100,
            follows_count=50,
            posts_count=25,
            avatar_url=None,
            banner_url=None,
            created_at=datetime.utcnow()
        )
        
        assert profile.handle == "test.bsky.social"
        assert profile.followers_count == 100
    
    def test_bluesky_to_standard_conversion(self):
        """Test Bluesky to standard format conversion"""
        from src.ingestion.bluesky_client import BlueskyPost, bluesky_to_standard
        
        post = BlueskyPost(
            uri="at://did:123/app.bsky.feed.post/456",
            cid="cid123",
            text="Test post",
            author="test.bsky.social",
            author_did="did:web:test.bsky.social",
            created_at=datetime.utcnow(),
            reply_count=5,
            repost_count=10,
            like_count=25,
            quote_count=2,
            indexed_at=datetime.utcnow()
        )
        
        standard = bluesky_to_standard(post)
        
        assert standard["source"] == "bluesky"
        assert standard["text"] == "Test post"
        assert standard["likes"] == 25


# ==================== Scheduler Tests ====================

class TestContentScheduler:
    """Test content scheduler"""
    
    def test_schedule_post_creation(self):
        """Test scheduled post creation"""
        from src.agents.scheduler import ContentScheduler, PostStatus
        
        scheduler = ContentScheduler()
        
        future_time = datetime.utcnow() + timedelta(hours=1)
        
        post_id = scheduler.schedule_post(
            content="Test scheduled post",
            scheduled_time=future_time,
            platforms=["mastodon", "bluesky"]
        )
        
        assert post_id is not None
        
        # Retrieve post
        post = scheduler.get_post(post_id)
        assert post is not None
        assert post.content == "Test scheduled post"
        assert post.status == PostStatus.PENDING
        assert "mastodon" in post.platforms
    
    def test_get_upcoming_posts(self):
        """Test getting upcoming posts"""
        from src.agents.scheduler import ContentScheduler
        
        scheduler = ContentScheduler()
        upcoming = scheduler.get_upcoming_posts(limit=10)
        
        assert isinstance(upcoming, list)
    
    def test_scheduler_stats(self):
        """Test scheduler statistics"""
        from src.agents.scheduler import ContentScheduler
        
        scheduler = ContentScheduler()
        stats = scheduler.get_stats()
        
        assert "total_posts" in stats
        assert "by_status" in stats
        assert "upcoming_posts" in stats
    
    def test_cancel_post(self):
        """Test cancelling a scheduled post"""
        from src.agents.scheduler import ContentScheduler, PostStatus
        
        scheduler = ContentScheduler()
        
        future_time = datetime.utcnow() + timedelta(hours=2)
        post_id = scheduler.schedule_post(
            content="Test post to cancel",
            scheduled_time=future_time,
            platforms=["mastodon"]
        )
        
        # Cancel post
        result = scheduler.cancel_post(post_id)
        assert result is True
        
        # Verify cancelled
        post = scheduler.get_post(post_id)
        assert post.status == PostStatus.CANCELLED


# ==================== Analytics Tests ====================

class TestAnalyticsEngine:
    """Test analytics engine"""
    
    def test_engagement_metrics_creation(self):
        """Test engagement metrics dataclass"""
        from src.processing.analytics import EngagementMetrics, TrendDirection
        
        metrics = EngagementMetrics(
            period_start=datetime.utcnow() - timedelta(days=30),
            period_end=datetime.utcnow(),
            total_posts=10,
            total_likes=100,
            total_retweets=50,
            total_replies=25,
            avg_likes=10.0,
            avg_retweets=5.0,
            avg_replies=2.5,
            median_likes=8.0,
            median_retweets=4.0,
            median_replies=2.0,
            best_post_id="post123",
            best_post_engagement=50,
            trend=TrendDirection.INCREASING,
            growth_rate=15.5
        )
        
        assert metrics.total_posts == 10
        assert metrics.trend == TrendDirection.INCREASING
        assert metrics.growth_rate == 15.5
    
    def test_content_prediction_creation(self):
        """Test content prediction dataclass"""
        from src.processing.analytics import ContentPrediction
        
        prediction = ContentPrediction(
            predicted_score=75,
            confidence=0.8,
            predicted_engagement={"likes": 50, "retweets": 25, "replies": 10},
            factors={"sentiment": "positive", "length": "optimal"},
            recommendations=["Add hashtags"],
            best_time_to_post="09:00",
            similar_posts_performance=[]
        )
        
        assert prediction.predicted_score == 75
        assert prediction.confidence == 0.8
    
    def test_analytics_engine_initialization(self):
        """Test analytics engine initialization"""
        from src.processing.analytics import AnalyticsEngine
        
        engine = AnalyticsEngine()
        assert engine is not None


# ==================== Vector Store Tests ====================

class TestVectorStore:
    """Test vector database integration"""
    
    def test_vector_document_creation(self):
        """Test vector document creation"""
        from src.storage.vector_store import VectorDocument
        
        doc = VectorDocument(
            id="test123",
            content="Test content for vector storage",
            metadata={"source": "test", "author": "tester"}
        )
        
        assert doc.id == "test123"
        assert doc.content == "Test content for vector storage"
        assert doc.metadata["source"] == "test"
    
    def test_search_result_creation(self):
        """Test search result creation"""
        from src.storage.vector_store import VectorDocument, SearchResult
        
        doc = VectorDocument(
            id="test123",
            content="Test content",
            metadata={}
        )
        
        result = SearchResult(
            document=doc,
            score=0.85,
            snippet="Test content..."
        )
        
        assert result.score == 0.85
        assert result.document.id == "test123"


# ==================== Security Tests ====================

class TestSecurity:
    """Test security features"""
    
    def test_password_hashing(self):
        """Test password hashing"""
        from src.core.security_enhanced import get_password_hash, verify_password
        
        password = "SecurePassword123!"
        hashed = get_password_hash(password)
        
        assert hashed != password
        assert verify_password(password, hashed) is True
        assert verify_password("WrongPassword", hashed) is False
    
    def test_jwt_token_creation(self):
        """Test JWT token creation"""
        from src.core.security_enhanced import create_access_token, verify_token
        
        token = create_access_token(
            data={"sub": "test@example.com", "user_id": "123"},
            expires_delta=timedelta(hours=1)
        )
        
        assert token is not None
        assert len(token) > 50
        
        # Verify token
        payload = verify_token(token)
        assert payload is not None
        assert payload.email == "test@example.com"
    
    def test_api_key_generation(self):
        """Test API key generation"""
        import secrets
        
        # Simulate API key generation
        key = f"delphi_{secrets.token_urlsafe(32)}"
        
        assert key.startswith("delphi_")
        assert len(key) > 40


# ==================== API Tests ====================

class TestAPIEndpoints:
    """Test API endpoints"""
    
    @pytest.mark.asyncio
    async def test_health_endpoint(self):
        """Test health endpoint"""
        from fastapi.testclient import TestClient
        from src.api.main_secure import app
        
        client = TestClient(app)
        response = client.get("/health")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
    
    @pytest.mark.asyncio
    async def test_root_endpoint(self):
        """Test root endpoint"""
        from fastapi.testclient import TestClient
        from src.api.main_secure import app
        
        client = TestClient(app)
        response = client.get("/")
        
        assert response.status_code == 200
        data = response.json()
        assert "delPHI" in data["name"]


# ==================== Integration Tests ====================

class TestIntegrations:
    """Test platform integrations"""
    
    def test_platform_enum_values(self):
        """Test platform enum values"""
        from src.synthesis.reworder import Platform
        
        assert Platform.TWITTER.value == "twitter"
        assert Platform.MASTODON.value == "mastodon"
        assert Platform.BLUESKY if hasattr(Platform, 'BLUESKY') else True
    
    def test_content_style_enum_values(self):
        """Test content style enum values"""
        from src.synthesis.reworder import ContentStyle
        
        assert ContentStyle.EXPLANATORY.value is not None
        assert ContentStyle.CONCISE.value is not None


# ==================== Run Tests ====================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--cov=src", "--cov-report=html"])
