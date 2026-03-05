"""
delPHI Oracle - Unit Tests for Core Modules

Test coverage for:
- Nitter client (RSS/HTML, not fake API)
- Vector store
- Event bus
- Analytics
- Export engine
"""

import pytest
from datetime import datetime, timedelta
from pathlib import Path
import sys
import asyncio

sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))


class TestNitterClient:
    """Test Nitter client with RSS/HTML (not fake API)"""

    def test_instance_initialization(self):
        """Test Nitter instance initialization"""
        from ingestion.nitter_client_fixed import NitterInstance
        
        instance = NitterInstance(url="https://nitter.example.com")
        
        assert instance.url == "https://nitter.example.com"
        assert instance.trust_score == 1.0
        assert instance.is_available() is True

    def test_instance_metrics_update(self):
        """Test instance metrics update on success/failure"""
        from ingestion.nitter_client_fixed import NitterInstance
        
        instance = NitterInstance(url="https://nitter.example.com")
        
        # Update on success
        instance.update_metrics(success=True, latency=2.5)
        assert instance.consecutive_failures == 0
        assert instance.trust_score > 0.9
        
        # Update on failure
        instance.update_metrics(success=False, latency=0.0, error="Timeout")
        assert instance.consecutive_failures == 1
        assert instance.trust_score < 1.0

    def test_instance_availability(self):
        """Test instance availability checks"""
        from ingestion.nitter_client_fixed import NitterInstance
        
        instance = NitterInstance(url="https://nitter.example.com")
        
        # Should be available initially
        assert instance.is_available() is True
        
        # Should be unavailable after 5 failures
        instance.consecutive_failures = 5
        assert instance.is_available() is False
        
        # Should be unavailable when rate limited
        instance.consecutive_failures = 0
        instance.rate_limit_remaining = 0
        instance.rate_limit_reset = datetime.utcnow() + timedelta(minutes=1)
        assert instance.is_available() is False

    def test_instance_headers(self):
        """Test instance headers generation"""
        from ingestion.nitter_client_fixed import NitterInstance
        
        instance = NitterInstance(url="https://nitter.example.com")
        headers = instance.get_headers()
        
        assert "User-Agent" in headers
        assert "Accept" in headers
        assert "rss+xml" in headers["Accept"]

    @pytest.mark.asyncio
    async def test_rss_parsing(self):
        """Test RSS feed parsing"""
        from ingestion.nitter_client_fixed import AdvancedNitterClient
        import feedparser
        
        # Sample RSS feed
        sample_rss = """
        <?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
            <channel>
                <title>Test User</title>
                <item>
                    <title>Test post content</title>
                    <link>https://twitter.com/user/status/123456</link>
                    <pubDate>Mon, 01 Jan 2024 12:00:00 +0000</pubDate>
                </item>
            </channel>
        </rss>
        """
        
        client = AdvancedNitterClient()
        feed = feedparser.parse(sample_rss)
        
        assert len(feed.entries) == 1
        assert feed.entries[0].title == "Test post content"
        assert 'status/123456' in feed.entries[0].link


class TestVectorStore:
    """Test vector store with lazy initialization"""

    def test_vector_document_creation(self):
        """Test vector document creation"""
        from storage.vector_store import VectorDocument
        
        doc = VectorDocument(
            id="test-doc-1",
            content="Test content",
            metadata={"source": "test"}
        )
        
        assert doc.id == "test-doc-1"
        assert doc.content == "Test content"
        assert doc.metadata["source"] == "test"
        assert isinstance(doc.created_at, datetime)

    def test_search_result_creation(self):
        """Test search result creation"""
        from storage.vector_store import SearchResult, VectorDocument
        
        doc = VectorDocument(
            id="test-doc-1",
            content="Test content",
            metadata={}
        )
        
        result = SearchResult(
            document=doc,
            score=0.95,
            snippet="Test..."
        )
        
        assert result.score == 0.95
        assert result.snippet == "Test..."


class TestEventBus:
    """Test event bus with error handling"""

    def test_event_creation(self):
        """Test event creation"""
        from core.event_bus import Event
        
        event = Event(
            event_type="test.event",
            data={"key": "value"}
        )
        
        assert event.event_type == "test.event"
        assert event.data["key"] == "value"
        assert isinstance(event.timestamp, datetime)

    def test_subscription_creation(self):
        """Test subscription creation"""
        from core.event_bus import Subscription
        
        async def handler(event):
            pass
        
        sub = Subscription(
            event_type="test.event",
            handler=handler
        )
        
        assert sub.event_type == "test.event"
        assert sub.handler == handler

    @pytest.mark.asyncio
    async def test_error_handler_registration(self):
        """Test error handler registration"""
        from core.event_bus import EventBus
        
        bus = EventBus()
        
        async def error_handler(event, error):
            pass
        
        bus.set_error_handler(error_handler)
        
        assert bus._error_handler == error_handler


class TestAnalytics:
    """Test analytics calculations"""

    def test_engagement_rate_calculation(self):
        """Test engagement rate calculation"""
        from processing.analytics import calculate_engagement_rate
        
        # Test with known values
        rate = calculate_engagement_rate(
            impressions=1000,
            likes=50,
            retweets=30,
            replies=20
        )
        
        assert rate == 10.0  # (50+30+20)/1000 * 100 = 10%
        
        # Test with zero impressions (should not divide by zero)
        rate_zero = calculate_engagement_rate(
            impressions=0,
            likes=50,
            retweets=30,
            replies=20
        )
        
        assert rate_zero == 0.0

    def test_sentiment_analysis_single(self):
        """Test single text sentiment analysis"""
        from processing.analytics import analyze_sentiment
        
        # Positive text
        result = analyze_sentiment("I love this product!")
        assert result['compound'] > 0
        
        # Negative text
        result = analyze_sentiment("This is terrible.")
        assert result['compound'] < 0
        
        # Neutral text
        result = analyze_sentiment("It's okay.")
        assert -0.1 < result['compound'] < 0.1

    def test_sentiment_analysis_batch(self):
        """Test batch sentiment analysis"""
        from processing.analytics import analyze_sentiment_batch
        
        texts = [
            "Great!",
            "Terrible!",
            "Okay."
        ]
        
        results = analyze_sentiment_batch(texts)
        
        assert len(results) == 3
        assert results[0]['compound'] > 0
        assert results[1]['compound'] < 0


class TestExportEngine:
    """Test export engine"""

    def test_export_format_validation(self):
        """Test export format validation"""
        from export.export_engine import ExportEngine
        
        exporter = ExportEngine()
        
        # Valid formats
        assert exporter._validate_format("json") is True
        assert exporter._validate_format("csv") is True
        assert exporter._validate_format("markdown") is True
        
        # Invalid format
        assert exporter._validate_format("invalid") is False

    def test_filename_generation(self):
        """Test filename generation"""
        from export.export_engine import ExportEngine
        
        exporter = ExportEngine()
        
        filename = exporter._generate_filename("json", "posts")
        
        assert filename.endswith(".json")
        assert "posts" in filename
        assert "delphi_export" in filename


class TestTextProcessor:
    """Test text processing utilities"""

    def test_text_truncation(self):
        """Test text truncation"""
        from processing.text_processor import truncate_text
        
        long_text = "A" * 500
        truncated = truncate_text(long_text, max_length=100)
        
        assert len(truncated) <= 100
        assert truncated.endswith("...")

    def test_hashtag_extraction(self):
        """Test hashtag extraction"""
        from processing.text_processor import extract_hashtags
        
        text = "Love #python and #coding! #opensource"
        hashtags = extract_hashtags(text)
        
        assert len(hashtags) == 3
        assert "#python" in hashtags
        assert "#coding" in hashtags
        assert "#opensource" in hashtags

    def test_mention_extraction(self):
        """Test mention extraction"""
        from processing.text_processor import extract_mentions
        
        text = "Thanks @elonmusk and @openai for the great tools!"
        mentions = extract_mentions(text)
        
        assert len(mentions) == 2
        assert "@elonmusk" in mentions
        assert "@openai" in mentions

    def test_url_extraction(self):
        """Test URL extraction"""
        from processing.text_processor import extract_urls
        
        text = "Check out https://example.com and http://test.org/page"
        urls = extract_urls(text)
        
        assert len(urls) == 2
        assert "https://example.com" in urls
        assert "http://test.org/page" in urls


class TestConfigValidation:
    """Test configuration validation"""

    def test_config_loading(self):
        """Test configuration loading"""
        from core.config import config
        
        assert config is not None
        assert hasattr(config, 'app')
        assert hasattr(config, 'database')
        assert hasattr(config, 'security')

    def test_nitter_instances(self):
        """Test Nitter instance loading"""
        from core.config import get_nitter_instances
        
        instances = get_nitter_instances()
        
        assert isinstance(instances, list)
        assert len(instances) > 0
        assert all(inst.startswith("http") for inst in instances)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
