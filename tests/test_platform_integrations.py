"""
delPHI Oracle - Tests for Unified Platform Integrations

Tests for:
- Unified platform interface
- Threads integration
- LinkedIn integration
- Reddit integration
- Discord integration
- Multi-platform posting
"""

import pytest
from datetime import datetime, timedelta
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))


# ==================== Platform Capabilities Tests ====================

class TestPlatformCapabilities:
    """Test platform capabilities dataclass"""

    def test_mastodon_capabilities(self):
        """Test Mastodon capabilities"""
        from src.integrations.unified_platforms import MastodonPoster, PlatformCapabilities

        poster = MastodonPoster()
        caps = poster.capabilities

        assert isinstance(caps, PlatformCapabilities)
        assert caps.max_text_length == 500
        assert caps.supports_images is True
        assert caps.supports_videos is True
        assert caps.supports_polls is True
        assert caps.supports_threads is True
        assert caps.max_images == 4

    def test_threads_capabilities(self):
        """Test Threads capabilities"""
        from src.integrations.unified_platforms import ThreadsPoster

        poster = ThreadsPoster()
        caps = poster.capabilities

        assert caps.max_text_length == 500
        assert caps.supports_images is True
        assert caps.supports_polls is False  # Threads doesn't support polls
        assert caps.max_images == 10

    def test_linkedin_capabilities(self):
        """Test LinkedIn capabilities"""
        from src.integrations.unified_platforms import LinkedInPoster

        poster = LinkedInPoster()
        caps = poster.capabilities

        assert caps.max_text_length == 3000
        assert caps.supports_images is True
        assert caps.supports_videos is True
        assert caps.max_images == 9

    def test_reddit_capabilities(self):
        """Test Reddit capabilities"""
        from src.integrations.unified_platforms import RedditPoster

        poster = RedditPoster()
        caps = poster.capabilities

        assert caps.max_text_length == 40000  # Reddit allows long posts
        assert caps.requires_title is True  # Reddit requires titles
        assert caps.supports_images is True
        assert caps.max_images == 20

    def test_discord_capabilities(self):
        """Test Discord capabilities"""
        from src.integrations.unified_platforms import DiscordPoster

        poster = DiscordPoster()
        caps = poster.capabilities

        assert caps.max_text_length == 2000  # Discord message limit
        assert caps.supports_images is True
        assert caps.supports_polls is False
        assert caps.max_images == 10  # Discord attachment limit


# ==================== PostContent Tests ====================

class TestPostContent:
    """Test PostContent validation"""

    def test_post_content_validation_success(self):
        """Test successful content validation"""
        from src.integrations.unified_platforms import PostContent, MediaAttachment
        from src.integrations.unified_platforms import MastodonPoster

        content = PostContent(
            text="Test post within limit",
            title=None
        )

        poster = MastodonPoster()
        valid, error = content.validate(poster.capabilities)

        assert valid is True
        assert error is None

    def test_post_content_validation_text_too_long(self):
        """Test content validation fails for long text"""
        from src.integrations.unified_platforms import PostContent
        from src.integrations.unified_platforms import DiscordPoster

        # Discord has 2000 char limit
        long_text = "x" * 3000
        content = PostContent(text=long_text)

        poster = DiscordPoster()
        valid, error = content.validate(poster.capabilities)

        assert valid is False
        assert "exceeds maximum length" in error

    def test_post_content_validation_missing_title(self):
        """Test content validation fails when title required"""
        from src.integrations.unified_platforms import PostContent
        from src.integrations.unified_platforms import RedditPoster

        content = PostContent(
            text="Test content",
            title=None  # Reddit requires title
        )

        poster = RedditPoster()
        valid, error = content.validate(poster.capabilities)

        assert valid is False
        assert "requires a title" in error

    def test_post_content_validation_too_many_images(self):
        """Test content validation fails for too many images"""
        from src.integrations.unified_platforms import PostContent, MediaAttachment
        from src.integrations.unified_platforms import MastodonPoster

        # Mastodon allows max 4 images
        media = [MediaAttachment(type='image', path=f"/path/{i}.jpg") for i in range(5)]
        content = PostContent(
            text="Test post",
            media=media
        )

        poster = MastodonPoster()
        valid, error = content.validate(poster.capabilities)

        assert valid is False
        assert "Maximum" in error and "images allowed" in error


# ==================== MediaAttachment Tests ====================

class TestMediaAttachment:
    """Test media attachment handling"""

    def test_media_attachment_with_path(self):
        """Test media attachment with file path"""
        from src.integrations.unified_platforms import MediaAttachment

        media = MediaAttachment(type='image', path="/path/to/image.jpg")
        assert media.type == 'image'
        assert media.path == "/path/to/image.jpg"

    def test_media_attachment_with_url(self):
        """Test media attachment with URL"""
        from src.integrations.unified_platforms import MediaAttachment

        media = MediaAttachment(type='image', url="https://example.com/image.jpg")
        assert media.type == 'image'
        assert media.url == "https://example.com/image.jpg"

    def test_media_attachment_with_data(self):
        """Test media attachment with binary data"""
        from src.integrations.unified_platforms import MediaAttachment

        media = MediaAttachment(type='image', data=b"fake image data")
        assert media.type == 'image'
        assert media.data == b"fake image data"

    def test_media_attachment_requires_source(self):
        """Test media attachment requires path, url, or data"""
        from src.integrations.unified_platforms import MediaAttachment

        with pytest.raises(ValueError, match="Must provide path, url, or data"):
            MediaAttachment(type='image')


# ==================== PostResult Tests ====================

class TestPostResult:
    """Test post result handling"""

    def test_post_result_success(self):
        """Test successful post result"""
        from src.integrations.unified_platforms import PostResult

        result = PostResult(
            success=True,
            platform="mastodon",
            post_id="12345",
            url="https://mastodon.social/@user/12345"
        )

        assert result.success is True
        assert result.post_id == "12345"
        assert result.error is None

    def test_post_result_failure(self):
        """Test failed post result"""
        from src.integrations.unified_platforms import PostResult

        result = PostResult(
            success=False,
            platform="mastodon",
            error="Authentication failed"
        )

        assert result.success is False
        assert result.error == "Authentication failed"
        assert result.post_id is None

    def test_post_result_auto_timestamp(self):
        """Test post result auto-generates timestamp"""
        from src.integrations.unified_platforms import PostResult

        result = PostResult(
            success=True,
            platform="mastodon"
        )

        assert result.posted_at is not None
        assert isinstance(result.posted_at, datetime)


# ==================== Platform Manager Tests ====================

class TestUnifiedPlatformManager:
    """Test unified platform manager"""

    def test_manager_initialization(self):
        """Test platform manager initializes correctly"""
        from src.integrations.unified_platforms import UnifiedPlatformManager

        manager = UnifiedPlatformManager()
        assert manager is not None

    def test_get_available_platforms(self):
        """Test getting available platforms"""
        from src.integrations.unified_platforms import UnifiedPlatformManager, PlatformType

        manager = UnifiedPlatformManager()
        platforms = manager.get_available_platforms()

        # Should have at least one platform if configured
        assert isinstance(platforms, list)

    def test_get_poster_for_platform(self):
        """Test getting poster for specific platform"""
        from src.integrations.unified_platforms import UnifiedPlatformManager, PlatformType

        manager = UnifiedPlatformManager()
        
        # Try to get Mastodon poster (may be None if not configured)
        poster = manager.get_poster(PlatformType.MASTODON)
        
        # If configured, should be a MastodonPoster instance
        if poster is not None:
            from src.integrations.unified_platforms import MastodonPoster
            assert isinstance(poster, MastodonPoster)

    def test_get_capabilities(self):
        """Test getting platform capabilities"""
        from src.integrations.unified_platforms import UnifiedPlatformManager, PlatformType

        manager = UnifiedPlatformManager()
        caps = manager.get_capabilities(PlatformType.MASTODON)

        if caps is not None:
            assert caps.max_text_length > 0
            assert isinstance(caps.supports_images, bool)


# ==================== Platform Type Enum Tests ====================

class TestPlatformType:
    """Test platform type enum"""

    def test_platform_type_values(self):
        """Test platform type enum values"""
        from src.integrations.unified_platforms import PlatformType

        assert PlatformType.MASTODON.value == "mastodon"
        assert PlatformType.BLUESKY.value == "bluesky"
        assert PlatformType.THREADS.value == "threads"
        assert PlatformType.LINKEDIN.value == "linkedin"
        assert PlatformType.REDDIT.value == "reddit"
        assert PlatformType.DISCORD.value == "discord"
        assert PlatformType.TWITTER.value == "twitter"
        assert PlatformType.PIXELFED.value == "pixelfed"
        assert PlatformType.LEMMY.value == "lemmy"


# ==================== Integration Tests (Require Credentials) ====================

class TestPlatformIntegrations:
    """Integration tests for platform posters (require credentials)"""

    @pytest.mark.skip(reason="Requires configured credentials")
    @pytest.mark.asyncio
    async def test_mastodon_authentication(self):
        """Test Mastodon authentication"""
        from src.integrations.unified_platforms import MastodonPoster

        poster = MastodonPoster()
        result = await poster.authenticate()

        # Should return True if credentials configured
        assert isinstance(result, bool)

    @pytest.mark.skip(reason="Requires configured credentials")
    @pytest.mark.asyncio
    async def test_threads_authentication(self):
        """Test Threads authentication"""
        from src.integrations.unified_platforms import ThreadsPoster

        poster = ThreadsPoster()
        result = await poster.authenticate()

        assert isinstance(result, bool)

    @pytest.mark.skip(reason="Requires configured credentials")
    @pytest.mark.asyncio
    async def test_linkedin_authentication(self):
        """Test LinkedIn authentication"""
        from src.integrations.unified_platforms import LinkedInPoster

        poster = LinkedInPoster()
        result = await poster.authenticate()

        assert isinstance(result, bool)

    @pytest.mark.skip(reason="Requires configured credentials")
    @pytest.mark.asyncio
    async def test_reddit_authentication(self):
        """Test Reddit authentication"""
        from src.integrations.unified_platforms import RedditPoster

        poster = RedditPoster()
        result = await poster.authenticate()

        assert isinstance(result, bool)

    @pytest.mark.skip(reason="Requires configured credentials")
    @pytest.mark.asyncio
    async def test_discord_authentication(self):
        """Test Discord authentication"""
        from src.integrations.unified_platforms import DiscordPoster

        poster = DiscordPoster()
        result = await poster.authenticate()

        assert isinstance(result, bool)


# ==================== Health Check Tests ====================

class TestHealthChecks:
    """Test platform health checks"""

    @pytest.mark.asyncio
    async def test_mastodon_health_check(self):
        """Test Mastodon health check endpoint"""
        from src.integrations.unified_platforms import MastodonPoster

        poster = MastodonPoster()
        
        # Health check should work without authentication
        result = await poster.health_check()
        
        # Should return boolean
        assert isinstance(result, bool)

    @pytest.mark.asyncio
    async def test_linkedin_health_check(self):
        """Test LinkedIn health check endpoint"""
        from src.integrations.unified_platforms import LinkedInPoster

        poster = LinkedInPoster()
        result = await poster.health_check()
        
        assert isinstance(result, bool)

    @pytest.mark.asyncio
    async def test_reddit_health_check(self):
        """Test Reddit health check endpoint"""
        from src.integrations.unified_platforms import RedditPoster

        poster = RedditPoster()
        result = await poster.health_check()
        
        assert isinstance(result, bool)


# ==================== Convenience Function Tests ====================

class TestConvenienceFunctions:
    """Test convenience functions"""

    @pytest.mark.asyncio
    async def test_post_to_platform_function(self):
        """Test post_to_platform convenience function"""
        from src.integrations.unified_platforms import post_to_platform

        # This will fail without credentials, but should return proper error
        result = await post_to_platform(
            platform="mastodon",
            text="Test post"
        )

        from src.integrations.unified_platforms import PostResult
        assert isinstance(result, PostResult)

    @pytest.mark.asyncio
    async def test_get_platform_capabilities_function(self):
        """Test get_platform_capabilities function"""
        from src.integrations.unified_platforms import get_platform_capabilities

        caps = await get_platform_capabilities("mastodon")

        # Should return dict with capability info or None if not configured
        if caps is not None:
            assert isinstance(caps, dict)
            assert "max_text_length" in caps


# ==================== Error Handling Tests ====================

class TestErrorHandling:
    """Test error handling in platform integrations"""

    @pytest.mark.asyncio
    async def test_post_without_authentication(self):
        """Test posting without authentication returns proper error"""
        from src.integrations.unified_platforms import MastodonPoster, PostContent

        # Create poster without credentials
        poster = MastodonPoster(access_token="invalid_token")
        content = PostContent(text="Test post")

        result = await poster.post(content)

        assert result.success is False
        assert result.error is not None

    @pytest.mark.asyncio
    async def test_post_to_unconfigured_platform(self):
        """Test posting to unconfigured platform"""
        from src.integrations.unified_platforms import UnifiedPlatformManager, PlatformType, PostContent

        manager = UnifiedPlatformManager()
        content = PostContent(text="Test")

        # Try to post to platform that's definitely not configured
        result = await manager.post_to_platform(PlatformType.THREADS, content)

        # Should return error if not configured
        assert isinstance(result, type(PostResult(success=False, platform="threads")))

    @pytest.mark.asyncio
    async def test_invalid_media_path_handling(self):
        """Test handling of invalid media paths"""
        from src.integrations.unified_platforms import MastodonPoster, PostContent, MediaAttachment

        poster = MastodonPoster(access_token="test_token")
        content = PostContent(
            text="Test",
            media=[MediaAttachment(type='image', path="/nonexistent/path.jpg")]
        )

        # Should handle gracefully, not crash
        result = await poster.post(content)
        assert isinstance(result, type(PostResult(success=False, platform="mastodon")))


# ==================== Run Tests ====================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--cov=src/integrations", "--cov-report=html"])
