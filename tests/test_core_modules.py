"""
delPHI Oracle - Core Module Tests
Comprehensive tests for core functionality: Nitter client, text processing, storage
"""

import pytest
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))


# ==================== Nitter Client Tests ====================

class TestFixedNitterClient:
    """Test fixed Nitter client (RSS + HTML scraping)"""

    def test_client_initialization(self):
        """Test client initializes correctly"""
        from src.ingestion.nitter_client_fixed import FixedNitterClient

        client = FixedNitterClient()
        assert client is not None
        assert client.instance_manager is not None

    def test_instance_manager_initialization(self):
        """Test instance manager initializes with configured instances"""
        from src.ingestion.nitter_client_fixed import NitterInstanceManager

        manager = NitterInstanceManager()
        assert len(manager.instances) > 0

    def test_cache_key_generation(self):
        """Test cache key generation"""
        from src.ingestion.nitter_client_fixed import FixedNitterClient

        client = FixedNitterClient()
        key1 = client._get_cache_key("/test", {'a': 1})
        key2 = client._get_cache_key("/test", {'a': 1})
        key3 = client._get_cache_key("/test", {'a': 2})

        assert key1 == key2  # Same params = same key
        assert key1 != key3  # Different params = different key

    def test_rss_item_parsing(self):
        """Test RSS item parsing"""
        from src.ingestion.nitter_client_fixed import FixedNitterClient

        client = FixedNitterClient()

        # Mock RSS item
        mock_item = {
            'title': 'Test tweet content',
            'link': 'https://nitter.net/user/status/123456',
            'published': 'Mon, 01 Jan 2024 12:00:00 GMT',
            'content': [{'value': 'Test tweet content 5 Likes 3 Retweets'}]
        }

        post = client._parse_rss_item(mock_item, 'testuser')

        assert post['author'] == 'testuser'
        assert post['id'] == '123456'
        assert 'Test tweet' in post['text']

    def test_profile_html_parsing(self):
        """Test profile HTML parsing"""
        from src.ingestion.nitter_client_fixed import FixedNitterClient

        client = FixedNitterClient()

        # Mock HTML
        html = """
        <html>
            <div class="profile-statlist">
                <li>
                    <span class="profile-stat-value">1,234</span>
                    <span class="profile-stat-label">Tweets</span>
                </li>
                <li>
                    <span class="profile-stat-value">567</span>
                    <span class="profile-stat-label">Following</span>
                </li>
                <li>
                    <span class="profile-stat-value">890</span>
                    <span class="profile-stat-label">Followers</span>
                </li>
            </div>
            <div class="profile-bio">Test bio text</div>
            <span class="profile-name">Display Name</span>
        </html>
        """

        profile = client._parse_profile_html(html, 'testuser')

        assert profile['username'] == 'testuser'
        assert profile['bio'] == 'Test bio text'
        assert profile['display_name'] == 'Display Name'
        assert profile['posts_count'] == 1234
        assert profile['following_count'] == 567
        assert profile['followers_count'] == 890


# ==================== Production Utilities Tests ====================

class TestProductionUtilities:
    """Test production utility functions"""

    def test_safe_divide_normal(self):
        """Test safe division with normal values"""
        from src.core.production_utils import prod

        result = prod.safe_divide(10, 2)
        assert result == 5.0

    def test_safe_divide_by_zero(self):
        """Test safe division by zero"""
        from src.core.production_utils import prod

        result = prod.safe_divide(10, 0, default=0.0)
        assert result == 0.0

    def test_safe_divide_custom_default(self):
        """Test safe division with custom default"""
        from src.core.production_utils import prod

        result = prod.safe_divide(10, 0, default=-1.0)
        assert result == -1.0

    def test_safe_parse_number_integer(self):
        """Test parsing integer strings"""
        from src.core.production_utils import prod

        assert prod.safe_parse_number("100") == 100.0
        assert prod.safe_parse_number("1,000") == 1000.0

    def test_safe_parse_number_thousands(self):
        """Test parsing K suffix"""
        from src.core.production_utils import prod

        assert prod.safe_parse_number("1.5K") == 1500.0
        assert prod.safe_parse_number("10K") == 10000.0

    def test_safe_parse_number_millions(self):
        """Test parsing M suffix"""
        from src.core.production_utils import prod

        assert prod.safe_parse_number("2M") == 2000000.0
        assert prod.safe_parse_number("1.5M") == 1500000.0

    def test_safe_parse_number_invalid(self):
        """Test parsing invalid strings"""
        from src.core.production_utils import prod

        assert prod.safe_parse_number("invalid", default=0) == 0.0
        assert prod.safe_parse_number("", default=-1) == -1.0
        assert prod.safe_parse_number(None, default=0) == 0.0

    def test_safe_get_nested_dict(self):
        """Test safe nested dict access"""
        from src.core.production_utils import prod

        data = {'a': {'b': {'c': 'value'}}}

        assert prod.safe_get(data, 'a', 'b', 'c') == 'value'
        assert prod.safe_get(data, 'a', 'x', 'c', default='default') == 'default'

    def test_safe_get_list_index(self):
        """Test safe list index access"""
        from src.core.production_utils import prod

        data = {'items': [1, 2, 3]}

        assert prod.safe_get(data, 'items', 0) == 1
        assert prod.safe_get(data, 'items', 10, default='none') == 'none'

    def test_clamp_value(self):
        """Test value clamping"""
        from src.core.production_utils import prod

        assert prod.clamp(5, 0, 10) == 5
        assert prod.clamp(-5, 0, 10) == 0
        assert prod.clamp(15, 0, 10) == 10

    def test_ensure_list(self):
        """Test ensure list conversion"""
        from src.core.production_utils import prod

        assert prod.ensure_list(None) == []
        assert prod.ensure_list([1, 2]) == [1, 2]
        assert prod.ensure_list((1, 2)) == [1, 2]
        assert prod.ensure_list({1, 2}) == [1, 2]
        assert prod.ensure_list(1) == [1]

    def test_batch_iterable(self):
        """Test batch iteration"""
        from src.core.production_utils import prod

        items = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        batches = list(prod.batch_iterable(items, 3))

        assert len(batches) == 4
        assert batches[0] == [1, 2, 3]
        assert batches[-1] == [10]


# ==================== Text Processor Tests ====================

class TestTextProcessor:
    """Test text processing functionality"""

    def test_clean_text_urls_removal(self):
        """Test URL removal from text"""
        from src.processing.text_processor import text_processor

        text = "Check this out: https://example.com/path"
        cleaned = text_processor.clean_text(text)

        assert "https://" not in cleaned
        assert "example.com" not in cleaned

    def test_clean_text_email_removal(self):
        """Test email removal from text"""
        from src.processing.text_processor import text_processor

        text = "Contact me at user@example.com for info"
        cleaned = text_processor.clean_text(text)

        assert "@example.com" not in cleaned

    def test_clean_text_whitespace_normalization(self):
        """Test whitespace normalization"""
        from src.processing.text_processor import text_processor

        text = "Multiple    spaces   and\ttabs"
        cleaned = text_processor.clean_text(text)

        assert "  " not in cleaned  # No multiple spaces
        assert "\t" not in cleaned  # No tabs

    def test_sentiment_analysis_positive(self):
        """Test positive sentiment detection"""
        from src.processing.text_processor import text_processor

        result = text_processor.analyze_sentiment("This is amazing! I love it!")

        assert result['overall'] == 'positive'
        assert result['compound'] > 0.5

    def test_sentiment_analysis_negative(self):
        """Test negative sentiment detection"""
        from src.processing.text_processor import text_processor

        result = text_processor.analyze_sentiment("This is terrible! I hate it!")

        assert result['overall'] == 'negative'
        assert result['compound'] < -0.5

    def test_sentiment_analysis_neutral(self):
        """Test neutral sentiment detection"""
        from src.processing.text_processor import text_processor

        result = text_processor.analyze_sentiment("The sky is blue.")

        assert result['overall'] == 'neutral'
        assert abs(result['compound']) < 0.3

    def test_keyword_extraction(self):
        """Test keyword extraction"""
        from src.processing.text_processor import text_processor

        text = "Python programming language is great for software development and data science"
        keywords = text_processor.extract_keywords(text)

        assert len(keywords) > 0
        assert 'python' in keywords or 'programming' in keywords

    def test_readability_calculation(self):
        """Test readability score calculation"""
        from src.processing.text_processor import text_processor

        simple_text = "The cat sat. The dog ran."
        complex_text = "The implementation of sophisticated algorithms requires comprehensive understanding of computational complexity."

        simple_score = text_processor.calculate_readability(simple_text)
        complex_score = text_processor.calculate_readability(complex_text)

        # Simple text should have higher readability score
        assert simple_score > complex_score

    def test_empty_text_handling(self):
        """Test empty text handling"""
        from src.processing.text_processor import text_processor

        assert text_processor.clean_text("") == ""
        assert text_processor.clean_text("   ") == ""

    def test_special_character_handling(self):
        """Test special character handling"""
        from src.processing.text_processor import text_processor

        text = "Special chars: @#$%^&*()<>[]{}|\\"
        cleaned = text_processor.clean_text(text)

        # Should handle without crashing
        assert isinstance(cleaned, str)


# ==================== Event Bus Tests ====================

class TestEventBus:
    """Test event bus functionality"""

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
        from src.core.event_bus import event_bus, EventType, Event

        received = []

        def handler(event):
            received.append(event)

        event_bus.subscribe(EventType.CUSTOM, handler)

        event = Event(
            type=EventType.CUSTOM,
            payload={"test": "data"},
            source="test"
        )
        await event_bus.publish(event)

        # Wait for processing
        await asyncio.sleep(0.1)

        assert len(received) > 0

    @pytest.mark.asyncio
    async def test_event_filtering(self):
        """Test event filtering"""
        from src.core.event_bus import event_bus, EventType, Event

        received = []

        def filter_fn(event):
            return event.payload.get("priority") == "high"

        def handler(event):
            received.append(event)

        event_bus.subscribe(EventType.CUSTOM, handler, filter_fn=filter_fn)

        # Low priority - should be filtered out
        low_event = Event(
            type=EventType.CUSTOM,
            payload={"priority": "low"},
            source="test"
        )
        await event_bus.publish(low_event)

        # High priority - should be received
        high_event = Event(
            type=EventType.CUSTOM,
            payload={"priority": "high"},
            source="test"
        )
        await event_bus.publish(high_event)

        await asyncio.sleep(0.1)

        assert len(received) == 1
        assert received[0].payload["priority"] == "high"

    @pytest.mark.asyncio
    async def test_once_subscription(self):
        """Test one-time subscription"""
        from src.core.event_bus import event_bus, EventType, Event

        received = []

        def handler(event):
            received.append(event)

        event_bus.subscribe(EventType.CUSTOM, handler, once=True)

        # Publish twice
        for i in range(2):
            event = Event(
                type=EventType.CUSTOM,
                payload={"count": i},
                source="test"
            )
            await event_bus.publish(event)

        await asyncio.sleep(0.1)

        # Should only receive first event
        assert len(received) == 1
        assert received[0].payload["count"] == 0

    def test_event_history(self):
        """Test event history retrieval"""
        from src.core.event_bus import event_bus, EventType, Event

        # Publish some events
        for i in range(5):
            event = Event(
                type=EventType.CUSTOM,
                payload={"index": i},
                source="test"
            )
            # Use sync publish for testing
            asyncio.create_task(event_bus.publish(event))

        # Get history
        history = event_bus.get_history(limit=10)

        assert len(history) > 0


# ==================== Run Tests ====================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--cov=src", "--cov-report=html"])
