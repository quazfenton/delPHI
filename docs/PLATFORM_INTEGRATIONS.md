# delPHI Platform Integration Guide

**Version:** 5.0  
**Last Updated:** March 5, 2026

---

## Overview

delPHI now supports **unified multi-platform posting** with a consistent interface across all supported social media platforms. This guide covers setup, configuration, and usage for all platform integrations.

---

## Supported Platforms

| Platform | Type | Text Limit | Images | Video | Polls | Threads | Status |
|----------|------|------------|--------|-------|-------|---------|--------|
| **Mastodon** | Fediverse | 500 | ✅ (4) | ✅ | ✅ | ✅ | ✅ Stable |
| **Bluesky** | AT Protocol | 300 | ✅ (4) | ❌ | ❌ | ❌ | ✅ Stable |
| **Threads** | Meta | 500 | ✅ (10) | ✅ | ❌ | ✅ | ✅ New |
| **LinkedIn** | Professional | 3000 | ✅ (9) | ✅ | ✅ | ❌ | ✅ New |
| **Reddit** | Forum | 40000 | ✅ (20) | ✅ | ✅ | ❌ | ✅ New |
| **Discord** | Chat | 2000 | ✅ (10) | ✅ | ❌ | ❌ | ✅ New |
| **Pixelfed** | Fediverse | 500 | ✅ (4) | ❌ | ❌ | ❌ | ✅ Stable |
| **Lemmy** | Fediverse | 10000 | ✅ | ✅ | ❌ | ❌ | ✅ Stable |

---

## Quick Start

### 1. Install Dependencies

```bash
# All dependencies are in requirements.txt
pip install -r requirements.txt
```

### 2. Configure API Keys

Add your API keys to `.env` or use environment variables:

```bash
# Mastodon
export MASTODON_ACCESS_TOKEN="your-token"

# Bluesky
export BLUESKY_IDENTIFIER="your-handle.bsky.social"
export BLUESKY_PASSWORD="your-password"

# Threads (Meta)
export THREADS_ACCESS_TOKEN="your-token"
export THREADS_USER_ID="your-user-id"

# LinkedIn
export LINKEDIN_ACCESS_TOKEN="your-token"

# Reddit
export REDDIT_CLIENT_ID="your-client-id"
export REDDIT_CLIENT_SECRET="your-secret"
export REDDIT_USERNAME="your-username"
export REDDIT_PASSWORD="your-password"

# Discord
export DISCORD_BOT_TOKEN="your-bot-token"
```

### 3. Basic Usage

```python
from src.integrations.unified_platforms import (
    post_to_platform,
    post_to_platforms,
    PostContent,
    MediaAttachment
)

# Post to a single platform
result = await post_to_platform(
    platform="mastodon",
    text="Hello from delPHI! 🚀"
)

print(f"Success: {result.success}")
print(f"Post ID: {result.post_id}")
print(f"URL: {result.url}")
```

### 4. Post to Multiple Platforms

```python
# Post to multiple platforms at once
results = await post_to_platforms(
    platforms=["mastodon", "bluesky", "linkedin"],
    text="Cross-posting with delPHI!",
    title="Optional title for LinkedIn/Reddit"
)

for platform, result in results.items():
    print(f"{platform}: {'✅' if result.success else '❌'}")
```

---

## Platform-Specific Setup

### Mastodon

1. Go to your instance settings (e.g., mastodon.social)
2. Navigate to **Development** → **New Application**
3. Create an application with `write` permissions
4. Copy the access token

```yaml
# config.yaml
platforms:
  mastodon:
    enabled: true
    instance_url: "https://mastodon.social"
    default_visibility: "public"  # public, unlisted, private, direct
```

### Bluesky

1. Create account at bsky.app
2. Generate app password in Settings → App Passwords
3. Use your handle (e.g., `username.bsky.social`)

```yaml
# config.yaml
api_keys:
  bluesky_identifier: "your-handle.bsky.social"
  bluesky_password: "your-app-password"
```

### Threads (Meta)

1. Go to [Meta Developer Dashboard](https://developers.facebook.com/)
2. Create a new app or select existing
3. Add Threads product
4. Generate access token
5. Get your User ID from the dashboard

```yaml
# config.yaml
api_keys:
  threads_access_token: "your-threads-token"
  threads_user_id: "your-user-id"
```

**Note:** Threads requires business/creator account for API access.

### LinkedIn

1. Go to [LinkedIn Developer Portal](https://www.linkedin.com/developers/)
2. Create an app
3. Request `w_member_social` permission
4. Generate access token using OAuth 2.0

```yaml
# config.yaml
api_keys:
  linkedin_access_token: "your-linkedin-token"

platforms:
  linkedin:
    enabled: true
    organization_id: ""  # Optional: for company page posts
```

### Reddit

1. Go to [Reddit App Preferences](https://www.reddit.com/prefs/apps)
2. Create a new application (select "script")
3. Note client_id and client_secret
4. Use your Reddit username and password

```yaml
# config.yaml
api_keys:
  reddit_client_id: "your-client-id"
  reddit_client_secret: "your-client-secret"
  reddit_username: "your-username"
  reddit_password: "your-password"

platforms:
  reddit:
    enabled: true
    default_subreddit: "yoursubreddit"  # Optional
    user_agent: "delPHI-Oracle/5.0 by /u/your-username"
```

**Important:** Reddit requires posting to a specific subreddit. Include it in post metadata:

```python
result = await post_to_platform(
    platform="reddit",
    text="Post content here",
    title="Required title for Reddit",
    subreddit="learnpython"  # Required!
)
```

### Discord

1. Go to [Discord Developer Portal](https://discord.com/developers)
2. Create a new application
3. Create a bot
4. Copy bot token
5. Invite bot to your server with `Send Messages` permission

```yaml
# config.yaml
api_keys:
  discord_bot_token: "your-bot-token"

platforms:
  discord:
    enabled: true
    default_channel_id: "123456789"  # Optional
```

**Note:** Discord requires a channel ID for posting:

```python
result = await post_to_platform(
    platform="discord",
    text="Message content",
    channel_id="123456789012345678"  # Required!
)
```

---

## Advanced Usage

### Posting with Media

```python
from src.integrations.unified_platforms import MediaAttachment

# Single image
result = await post_to_platform(
    platform="mastodon",
    text="Check out this image!",
    media_paths=["/path/to/image.jpg"]
)

# Multiple images (platform-dependent limits)
result = await post_to_platforms(
    platforms=["mastodon", "bluesky"],
    text="Photo dump!",
    media_paths=[
        "/path/to/image1.jpg",
        "/path/to/image2.jpg",
        "/path/to/image3.jpg"
    ]
)

# With alt text for accessibility
media = MediaAttachment(
    type='image',
    path="/path/to/image.jpg",
    alt_text="Description for accessibility"
)

content = PostContent(
    text="Accessible post",
    media=[media]
)
```

### Posting Links

```python
# LinkedIn article share
result = await post_to_platform(
    platform="linkedin",
    text="Great article about AI!",
    link_url="https://example.com/article"
)

# Reddit link post
result = await post_to_platform(
    platform="reddit",
    title="Check this out",
    link_url="https://example.com/article",
    subreddit="technology"
)
```

### Creating Polls

```python
# Mastodon poll
result = await post_to_platform(
    platform="mastodon",
    text="What's your favorite language?",
    poll_options=["Python", "JavaScript", "Rust", "Go"],
    poll_duration_hours=24
)
```

### Scheduling Posts

```python
from datetime import datetime, timedelta

# Schedule for tomorrow at 9 AM
tomorrow_9am = datetime.utcnow().replace(hour=9) + timedelta(days=1)

from src.agents.scheduler import scheduler

post_id = scheduler.schedule_post(
    content="Scheduled post content",
    scheduled_time=tomorrow_9am,
    platforms=["mastodon", "bluesky", "linkedin"]
)
```

### Platform-Specific Content Adaptation

```python
from src.integrations.unified_platforms import (
    UnifiedPlatformManager,
    PlatformType,
    PostContent
)

manager = UnifiedPlatformManager()

# Create base content
base_content = PostContent(
    text="Long form content that might need adaptation for different platforms...",
    title="Optional title"
)

# Adapt for each platform
results = await manager.post_to_platforms(
    platforms=[PlatformType.MASTODON, PlatformType.LINKEDIN, PlatformType.REDDIT],
    content=base_content
)
```

### Error Handling

```python
from src.integrations.unified_platforms import PostResult

results = await post_to_platforms(
    platforms=["mastodon", "bluesky", "threads"],
    text="Test post"
)

for platform, result in results.items():
    if result.success:
        print(f"✅ {platform}: {result.url}")
    else:
        print(f"❌ {platform}: {result.error}")
        
        # Retry logic
        if "rate limit" in result.error.lower():
            print(f"Rate limited on {platform}, waiting...")
            await asyncio.sleep(60)
            # Retry...
```

### Health Checks

```python
from src.integrations.unified_platforms import platform_manager

# Check all platforms
health_status = await platform_manager.health_check_all()

for platform, is_healthy in health_status.items():
    status = "✅" if is_healthy else "❌"
    print(f"{status} {platform.value}")
```

### Getting Platform Capabilities

```python
from src.integrations.unified_platforms import get_platform_capabilities

# Check if platform supports images
caps = await get_platform_capabilities("mastodon")

print(f"Max text length: {caps['max_text_length']}")
print(f"Supports images: {caps['supports_images']}")
print(f"Max images: {caps['max_images']}")
```

---

## Unified Platform Manager API

### Classes

#### `PlatformPoster` (Abstract Base Class)

```python
class PlatformPoster(ABC):
    @property
    @abstractmethod
    def platform_type(self) -> PlatformType:
        pass
    
    @property
    @abstractmethod
    def capabilities(self) -> PlatformCapabilities:
        pass
    
    async def authenticate(self) -> bool:
        pass
    
    async def post(self, content: PostContent) -> PostResult:
        pass
```

#### `PostContent`

```python
@dataclass
class PostContent:
    text: str
    media: Optional[List[MediaAttachment]] = None
    title: Optional[str] = None  # For Reddit/LinkedIn
    link_url: Optional[str] = None
    poll_options: Optional[List[str]] = None
    poll_duration_hours: int = 24
    scheduled_time: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def validate(self, capabilities: PlatformCapabilities) -> Tuple[bool, Optional[str]]:
        """Validate content against platform capabilities"""
```

#### `PostResult`

```python
@dataclass
class PostResult:
    success: bool
    platform: str
    post_id: Optional[str] = None
    url: Optional[str] = None
    error: Optional[str] = None
    platform_response: Optional[Dict] = None
    posted_at: Optional[datetime] = None
    engagement: Dict[str, int] = field(default_factory=dict)
```

#### `UnifiedPlatformManager`

```python
class UnifiedPlatformManager:
    def get_poster(self, platform: PlatformType) -> Optional[PlatformPoster]:
        """Get poster for specific platform"""
    
    def get_available_platforms(self) -> List[PlatformType]:
        """Get list of configured platforms"""
    
    async def post_to_platform(
        self,
        platform: PlatformType,
        content: PostContent
    ) -> PostResult:
        """Post to single platform"""
    
    async def post_to_platforms(
        self,
        platforms: List[PlatformType],
        content: PostContent
    ) -> Dict[PlatformType, PostResult]:
        """Post to multiple platforms"""
    
    async def health_check_all(self) -> Dict[PlatformType, bool]:
        """Check health of all platforms"""
```

---

## Best Practices

### 1. Respect Platform Limits

```python
from src.integrations.unified_platforms import get_platform_capabilities

# Check limits before posting
caps = await get_platform_capabilities("twitter")

if len(content) > caps['max_text_length']:
    # Truncate or split into thread
    content = content[:caps['max_text_length'] - 3] + "..."
```

### 2. Add Delays Between Posts

```python
# Avoid rate limits with delays
platforms = ["mastodon", "bluesky", "linkedin", "threads"]

for i, platform in enumerate(platforms):
    result = await post_to_platform(platform, text)
    if i < len(platforms) - 1:
        await asyncio.sleep(2)  # 2 second delay
```

### 3. Handle Errors Gracefully

```python
results = await post_to_platforms(
    platforms=["mastodon", "bluesky", "threads"],
    text="Important announcement"
)

failed_platforms = []
for platform, result in results.items():
    if not result.success:
        failed_platforms.append(platform)
        logger.error(f"Failed to post to {platform}: {result.error}")

if failed_platforms:
    # Notify admin or retry later
    print(f"Failed platforms: {failed_platforms}")
```

### 4. Use Platform-Specific Formatting

```python
# Mastodon: Use hashtags
mastodon_text = text + " #Python #Programming"

# LinkedIn: More professional tone
linkedin_text = f"Professional insight: {text}"

# Reddit: Include call-to-action
reddit_text = f"{text}\n\nWhat are your thoughts?"
```

### 5. Test Without Posting

```python
# Validate content without posting
from src.integrations.unified_platforms import MastodonPoster

poster = MastodonPoster()
content = PostContent(text="Test")

valid, error = content.validate(poster.capabilities)
if not valid:
    print(f"Content validation failed: {error}")
```

---

## Troubleshooting

### Common Issues

#### "Authentication failed"

**Cause:** Invalid or missing API credentials

**Solution:**
1. Verify API keys in `.env` or config.yaml
2. Check token expiration (some tokens expire)
3. Regenerate tokens if needed

#### "Text exceeds maximum length"

**Cause:** Content too long for platform

**Solution:**
```python
# Truncate intelligently
if len(text) > max_length:
    # Find last sentence boundary
    truncated = text[:max_length-3].rsplit('.', 1)[0] + '...'
```

#### "Media upload failed"

**Cause:** File too large, unsupported format, or missing permissions

**Solution:**
1. Check file size against platform limits
2. Verify file format (JPG, PNG, GIF typically supported)
3. Ensure API token has media upload permissions

#### "Rate limit exceeded"

**Cause:** Too many requests in short time

**Solution:**
```python
# Implement exponential backoff
from src.core.production_utils import retry_on_failure

@retry_on_failure(max_retries=3, delay=5.0)
async def post_with_retry(platform, content):
    return await post_to_platform(platform, content)
```

#### "Subreddit not found" (Reddit)

**Cause:** Invalid subreddit or lacking permissions

**Solution:**
1. Verify subreddit name (no r/ prefix)
2. Ensure account has karma to post
3. Check if subreddit requires account age

---

## API Reference

### Convenience Functions

```python
# Post to single platform
async def post_to_platform(
    platform: str,
    text: str,
    title: Optional[str] = None,
    media_paths: Optional[List[str]] = None,
    **kwargs
) -> PostResult

# Post to multiple platforms
async def post_to_platforms(
    platforms: List[str],
    text: str,
    title: Optional[str] = None,
    media_paths: Optional[List[str]] = None,
    **kwargs
) -> Dict[str, PostResult]

# Get platform capabilities
async def get_platform_capabilities(platform: str) -> Optional[Dict]
```

### Environment Variables

| Variable | Platform | Required |
|----------|----------|----------|
| `MASTODON_ACCESS_TOKEN` | Mastodon | For posting |
| `BLUESKY_IDENTIFIER` | Bluesky | For posting |
| `BLUESKY_PASSWORD` | Bluesky | For posting |
| `THREADS_ACCESS_TOKEN` | Threads | For posting |
| `THREADS_USER_ID` | Threads | For posting |
| `LINKEDIN_ACCESS_TOKEN` | LinkedIn | For posting |
| `REDDIT_CLIENT_ID` | Reddit | For posting |
| `REDDIT_CLIENT_SECRET` | Reddit | For posting |
| `REDDIT_USERNAME` | Reddit | For posting |
| `REDDIT_PASSWORD` | Reddit | For posting |
| `DISCORD_BOT_TOKEN` | Discord | For posting |

---

## Examples

### Example 1: Cross-Post Blog Article

```python
from src.integrations.unified_platforms import post_to_platforms

# Share new blog post across platforms
results = await post_to_platforms(
    platforms=["mastodon", "bluesky", "linkedin", "reddit"],
    text="Just published: Advanced Python Techniques for Social Media Automation\n\n"
         "Learn how to build powerful automation tools with Python.",
    title="Advanced Python Techniques for Social Media Automation",  # For LinkedIn/Reddit
    link_url="https://yourblog.com/python-automation",
    subreddit="Python"  # For Reddit
)

# Log results
for platform, result in results.items():
    if result.success:
        print(f"✅ Posted to {platform}: {result.url}")
    else:
        print(f"❌ Failed on {platform}: {result.error}")
```

### Example 2: Image Gallery Post

```python
from src.integrations.unified_platforms import post_to_platforms

# Share multiple images
image_paths = [
    "media/event1.jpg",
    "media/event2.jpg",
    "media/event3.jpg",
    "media/event4.jpg"
]

results = await post_to_platforms(
    platforms=["mastodon", "bluesky"],  # Both support multiple images
    text="Highlights from today's tech conference! 📸 #TechConf2026",
    media_paths=image_paths
)
```

### Example 3: Scheduled Multi-Platform Campaign

```python
from datetime import datetime, timedelta
from src.agents.scheduler import scheduler

# Schedule posts for product launch
launch_time = datetime.utcnow().replace(hour=10, minute=0) + timedelta(days=7)

# Teaser (7 days before)
scheduler.schedule_post(
    content="Something big is coming... 🚀 #ProductLaunch",
    scheduled_time=launch_time - timedelta(days=7),
    platforms=["mastodon", "bluesky", "threads"]
)

# Announcement (launch day)
scheduler.schedule_post(
    content="Introducing our latest innovation! Learn more: https://example.com",
    scheduled_time=launch_time,
    platforms=["mastodon", "bluesky", "linkedin", "threads", "reddit"],
    title="Revolutionary New Product Launch"
)
```

### Example 4: Platform-Specific Content

```python
from src.integrations.unified_platforms import (
    UnifiedPlatformManager,
    PlatformType,
    PostContent
)

manager = UnifiedPlatformManager()

# Create platform-specific content
posts = {
    PlatformType.MASTODON: PostContent(
        text="🧵 Thread: Let's talk about AI ethics in social media automation...\n\n"
             "1/5 First, we need to consider the impact on user privacy..."
    ),
    PlatformType.LINKEDIN: PostContent(
        text="The intersection of AI ethics and social media automation presents "
             "significant considerations for product development. Key factors include:\n\n"
             "• User privacy and data protection\n"
             "• Transparency in automated decisions\n"
             "• Responsible AI deployment",
        title="AI Ethics in Social Media Automation"
    ),
    PlatformType.REDDIT: PostContent(
        text="I've been working on AI-powered social media tools and wanted to share "
             "some thoughts on ethical considerations. What does the community think "
             "about automated posting and user trust?",
        title="Discussion: AI Ethics in Social Media Automation"
    )
}

# Post to each platform with tailored content
for platform, content in posts.items():
    result = await manager.post_to_platform(platform, content)
    print(f"{platform.value}: {'✅' if result.success else '❌'}")
```

---

## Contributing

To add a new platform:

1. Create a new class inheriting from `PlatformPoster`
2. Implement required abstract methods
3. Add platform type to `PlatformType` enum
4. Register in `UnifiedPlatformManager._initialize_posters()`
5. Add tests in `tests/test_platform_integrations.py`
6. Update this documentation

Example:

```python
class NewPlatformPoster(PlatformPoster):
    @property
    def platform_type(self) -> PlatformType:
        return PlatformType.NEWPLATFORM
    
    @property
    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            max_text_length=1000,
            supports_images=True,
            # ... etc
        )
    
    async def authenticate(self) -> bool:
        # Implement authentication
        pass
    
    async def post(self, content: PostContent) -> PostResult:
        # Implement posting logic
        pass
```

---

## Support

- **Documentation:** See `docs/` directory
- **Issues:** Open a GitHub issue
- **Discussions:** GitHub Discussions tab

---

**Last Updated:** March 5, 2026  
**Version:** 5.0
