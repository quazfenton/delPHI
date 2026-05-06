# Alternative Frontend Guide

Privacy-focused alternative frontends for major platforms.

## Overview

delPHI now supports **privacy-focused alternative frontends** for all major platforms. These frontends are:

- ✅ **Open source** - Code is publicly auditable
- ✅ **Privacy-focused** - No tracking, no ads, no JavaScript
- ✅ **Self-hostable** - Can run your own instance
- ✅ **API-compatible** - Drop-in replacements
- ✅ **Free to use** - No authentication required
- ✅ **Federated** - Multiple instances with failover

## Supported Platforms

| Platform | Alternative Frontends | Instances | Status |
|----------|---------------------|-----------|--------|
| **Reddit** | Libreddit, Teddit | 4 | ✅ Complete |
| **YouTube** | Piped, Invidious | 7 | ✅ Complete |
| **TikTok** | ProxiTok | 2 | ✅ Complete |
| **Medium** | Scribe | 2 | ✅ Complete |
| **Google Search** | Whoogle | 3 | ✅ Complete |
| **Google Translate** | Lingva | 2 | ✅ Complete |
| **Imgur** | Rimgu | 2 | ✅ Complete |
| **Wikipedia** | Wikiless | 2 | ✅ Complete |
| **Twitter/X** | Nitter | 10+ | ✅ Complete |

**Total:** 9 platforms, 34+ instances

## Quick Start

```python
from src.ingestion.alternative_frontends import get_alternative_client

# Initialize client
client = get_alternative_client()

# Reddit - Get subreddit posts
posts = await client.reddit.get_subreddit_posts("python", sort="hot", limit=25)
for post in posts:
    print(f"{post['title']} - {post['score']} points")

# YouTube - Search videos
videos = await client.youtube.search("python tutorial", limit=10)
for video in videos:
    print(f"{video['title']} by {video['uploader']}")

# TikTok - Get user videos
videos = await client.tiktok.get_user_videos("username", limit=20)

# Medium - Read article (bypass paywall)
article = await client.medium.get_article("https://medium.com/@user/article-title")
print(f"Title: {article['title']}")
print(f"Content: {article['content'][:500]}...")

# Google Search - Web search
results = await client.search.web("python tutorial", limit=20)

# Translate - Translate text
translation = await client.translate.translate(
    "Hello, world!",
    target_lang="es",
    source_lang="en"
)
print(f"Spanish: {translation['translated_text']}")

# Cleanup
await client.close()
```

## API Reference

### Reddit (Libreddit/Teddit)

```python
from src.ingestion.alternative_frontends import get_libreddit_client

client = get_libreddit_client()

# Get subreddit posts
posts = await client.get_subreddit_posts(
    subreddit="python",
    sort="hot",  # hot, new, rising, top, controversial
    limit=25
)

# Get user posts
posts = await client.get_user_posts(
    username="spez",
    limit=25
)

# Post structure
{
    'id': 'abc123',
    'title': 'Post title',
    'author': 'username',
    'content': 'Self post text',
    'url': 'https://reddit.com/r/python/comments/abc123/...',
    'score': 1234,
    'num_comments': 56,
    'created_utc': 1234567890,
    'subreddit': 'python',
    'source': 'libreddit'
}
```

### YouTube (Piped/Invidious)

```python
from src.ingestion.alternative_frontends import get_piped_client

client = get_piped_client()

# Search videos
videos = await client.search(
    query="python tutorial",
    filter="videos",  # videos, channels, playlists
    limit=20
)

# Get video info
info = await client.get_video_info("dQw4w9WgXcQ")

# Video structure
{
    'id': 'dQw4w9WgXcQ',
    'title': 'Video title',
    'uploader': 'Channel name',
    'views': 1234567,
    'duration': 213,
    'thumbnail': 'https://...',
    'uploaded': '2 days ago',
    'source': 'piped'
}
```

### TikTok (ProxiTok)

```python
from src.ingestion.alternative_frontends import get_proxitok_client

client = get_proxitok_client()

# Get user videos
videos = await client.get_user_videos(
    username="charlidamelio",
    limit=20
)

# Video structure
{
    'id': '1234567890',
    'description': 'Video description',
    'views': 1234567,
    'likes': 123456,
    'comments': 1234,
    'shares': 567,
    'url': 'https://...',
    'source': 'proxitok'
}
```

### Medium (Scribe)

```python
from src.ingestion.alternative_frontends import get_scribe_client

client = get_scribe_client()

# Get article (bypasses paywall)
article = await client.get_article(
    url="https://medium.com/@user/article-title-abc123"
)

# Article structure
{
    'title': 'Article title',
    'content': 'Full article content...',
    'author': 'Author name',
    'published_date': '2024-01-01',
    'url': 'https://medium.com/...',
    'source': 'scribe'
}
```

### Google Search (Whoogle)

```python
from src.ingestion.alternative_frontends import get_whoogle_client

client = get_whoogle_client()

# Web search
results = await client.search(
    query="python tutorial",
    search_type="search",  # search, images, news, videos
    limit=20
)

# Result structure
{
    'title': 'Result title',
    'url': 'https://...',
    'snippet': 'Result snippet...',
    'source': 'whoogle'
}
```

### Translation (Lingva)

```python
from src.ingestion.alternative_frontends import get_lingva_client

client = get_lingva_client()

# Translate text
translation = await client.translate(
    text="Hello, world!",
    target_lang="es",  # target language
    source_lang="en"   # source language (auto for auto-detect)
)

# Translation structure
{
    'translated_text': '¡Hola, mundo!',
    'source_language': 'en',
    'target_language': 'es',
    'original_text': 'Hello, world!',
    'source': 'lingva'
}
```

## Instance Management

### Automatic Failover

The client automatically handles instance failover:

```python
# All requests automatically try instances in order of trust score
posts = await client.reddit.get_subreddit_posts("python")
# If instance 1 fails, tries instance 2, etc.
```

### Manual Instance Selection

```python
from src.ingestion.alternative_frontends import (
    LIBREDDIT_INSTANCES,
    InstanceManager,
    AlternativeInstance
)

# Create custom instance list
custom_instances = [
    AlternativeInstance("my-instance", "https://my-instance.com", "reddit"),
]

# Create manager with custom instances
manager = InstanceManager("reddit", custom_instances)

# Get specific instance
instance = await manager.get_best_instance()
```

### Health Monitoring

Instances are automatically health-checked every 10 minutes:

```python
# Health check happens automatically
# Trust scores updated based on:
# - Response time
# - Success rate
# - Consecutive failures

# Manually check instance health
await manager._perform_health_check()
```

## Configuration

### Environment Variables

```bash
# Custom instance lists (comma-separated)
LIBREDDIT_INSTANCES=https://instance1.com,https://instance2.com
PIPED_INSTANCES=https://piped1.com,https://piped2.com
PROXITOK_INSTANCES=https://proxitok1.com

# Instance timeout (seconds)
INSTANCE_TIMEOUT=30

# Health check interval (minutes)
HEALTH_CHECK_INTERVAL=10

# Max retries
MAX_RETRIES=3

# Retry delay (seconds)
RETRY_DELAY=1.0
```

### Config File

Add to `config.yaml`:

```yaml
alternative_frontends:
  reddit:
    instances:
      - https://libreddit.privacy.com.hk
      - https://teddit.net
    timeout: 30
    max_retries: 3
  
  youtube:
    instances:
      - https://pipedapi.kavin.rocks
      - https://invidious.io.lol
    timeout: 30
    max_retries: 3
  
  tiktok:
    instances:
      - https://proxitok.pabloferreiro.es
    timeout: 30
    max_retries: 3
```

## Self-Hosting

### Docker Deployment

```bash
# Libreddit
docker run -d -p 8080:8080 libreddit/libreddit

# Piped
docker run -d -p 8080:8080 1337kavin/piped

# ProxiTok
docker run -d -p 8080:8080 marktextor/proxitok

# Scribe
docker run -d -p 8080:8080 ahhzz/scribe

# Whoogle
docker run -d -p 5000:5000 benbusby/whoogle-search

# Lingva
docker run -d -p 3000:3000 thedaviddelta/lingva-translate
```

### Systemd Service

```ini
[Unit]
Description=Libreddit Instance
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=/opt/libreddit
ExecStart=/opt/libreddit/libreddit
Restart=always

[Install]
WantedBy=multi-user.target
```

## Comparison: Official API vs Alternative Frontend

| Feature | Official API | Alternative Frontend |
|---------|-------------|---------------------|
| **Authentication** | Required | ❌ Not required |
| **Rate Limits** | Strict | ✅ None/Lenient |
| **Tracking** | Yes | ❌ None |
| **Ads** | Yes | ❌ None |
| **JavaScript** | Required | ❌ Not required |
| **API Access** | Limited | ✅ Full access |
| **Cost** | Paid tiers | ✅ Free |
| **Self-hostable** | ❌ No | ✅ Yes |
| **Privacy** | Low | ✅ High |
| **Open Source** | Varies | ✅ Yes |

## Best Practices

### 1. Use Multiple Instances

```python
# Configure multiple instances for failover
LIBREDDIT_INSTANCES = [
    "https://libreddit.privacy.com.hk",
    "https://libreddit.kavin.rocks",
    "https://teddit.net",
]
```

### 2. Handle Rate Limits Gracefully

```python
try:
    posts = await client.get_subreddit_posts("python")
except RateLimitError:
    # Client automatically fails over to next instance
    logger.warning("Rate limited, trying next instance")
```

### 3. Cache Responses

```python
from functools import lru_cache

@lru_cache(maxsize=1000)
async def get_cached_posts(subreddit: str):
    return await client.get_subreddit_posts(subreddit)
```

### 4. Respect Instance
```python
# Add delays between requests
await asyncio.sleep(1.0)  # 1 second delay

# Use provided rate limit headers
if 'Retry-After' in response.headers:
    wait_time = int(response.headers['Retry-After'])
    await asyncio.sleep(wait_time)
```

## Troubleshooting

### Instance Unavailable

```python
# Check instance health
instance = await manager.get_best_instance()
print(f"Trust score: {instance.trust_score}")
print(f"Available: {instance.is_available()}")

# If all instances down, exception raised
# IngestionError: No instances available for reddit
```

### Slow Responses

```python
# Check instance latency
for inst in manager.instances.values():
    print(f"{inst.name}: {inst.latency}ms")

# Low latency instances preferred automatically
```

### Content Not Loading

```python
# Some instances may have geo-blocks
# Try different instance
instance = await manager.get_best_instance()
print(f"Instance location: {instance.name}")
```

## Contributing

### Add New Instance

```python
# Add to instance list
NEW_INSTANCE = AlternativeInstance(
    name="my-instance",
    base_url="https://my-instance.com",
    platform="reddit"
)

LIBREDDIT_INSTANCES.append(NEW_INSTANCE)
```

### Add New Platform

```python
# 1. Define instances
MYPLATFORM_INSTANCES = [
    AlternativeInstance("instance1", "https://...", "myplatform"),
]

# 2. Create client class
class MyPlatformClient:
    def __init__(self):
        self.manager = InstanceManager("myplatform", MYPLATFORM_INSTANCES)
    
    async def get_data(self, param: str):
        instance = await self.manager.get_best_instance()
        # ... implementation

# 3. Add to unified client
class AlternativeFrontendClient:
    def __init__(self):
        # ... existing
        self.myplatform = MyPlatformClient()
```

## Resources

- [Privacy-Respecting Frontends List](https://github.com/nicolas-gaillard/awesome-privacy-respecting-frontends)
- [Libreddit Instances](https://github.com/libreddit/libreddit-instances)
- [Piped Instances](https://github.com/TeamPiped/Piped/wiki/Instances)
- [Invidious Instances](https://api.invidious.io/)
- [ProxiTok Instances](https://github.com/pablouser1/ProxiTok/wiki/Instances)
- [Scribe Instances](https://github.com/NicolasConstant/scribe-instances)
- [Whoogle Instances](https://github.com/benbusby/whoogle-search#instances)
- [Lingva Instances](https://github.com/TheDavidDelta/lingva-translate#instances)

## License

This module is part of delPHI Oracle. See main LICENSE for details.
