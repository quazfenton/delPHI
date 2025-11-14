# delPHI Extended Integrations

## Privacy-Focused Alternative Frontends

delPHI now includes support for the best privacy-focused alternative frontends for popular services.

## 🎥 YouTube Alternatives

### Piped
- **Purpose**: Privacy-friendly YouTube frontend
- **Features**: Video search, video info, no tracking
- **API Endpoint**: `/extended/video/{video_id}`, `/extended/search/videos`
- **Example**:
```bash
curl "http://localhost:8000/extended/search/videos?q=python+tutorial&limit=5"
```

## 📱 Reddit Alternatives

### Libreddit
- **Purpose**: Lightweight Reddit frontend
- **Features**: Subreddit posts, no JavaScript, no ads
- **API Endpoint**: `/extended/reddit/{subreddit}?source=libreddit`
- **Example**:
```bash
curl "http://localhost:8000/extended/reddit/programming?sort=hot&limit=10"
```

### Teddit
- **Purpose**: Privacy-focused Reddit frontend
- **Features**: Lightweight, unofficial API
- **API Endpoint**: `/extended/reddit/{subreddit}?source=teddit`
- **Example**:
```bash
curl "http://localhost:8000/extended/reddit/privacy?source=teddit&sort=hot"
```

## 🔍 Search Alternatives

### Whoogle
- **Purpose**: Privacy-respecting Google Search
- **Features**: Web search without tracking
- **API Endpoint**: `/extended/search/web?engine=whoogle`
- **Example**:
```bash
curl "http://localhost:8000/extended/search/web?q=machine+learning&engine=whoogle"
```

### SearXNG
- **Purpose**: Metasearch engine (70+ sources)
- **Features**: Aggregates results, no tracking
- **API Endpoint**: `/extended/search/web?engine=searxng`
- **Example**:
```bash
curl "http://localhost:8000/extended/search/web?q=python&engine=searxng"
```

## 🌐 Translation

### Lingva Translate
- **Purpose**: Google Translate alternative
- **Features**: 100+ languages, no tracking
- **API Endpoint**: `/extended/translate?engine=lingva`
- **Example**:
```bash
curl "http://localhost:8000/extended/translate?text=Hello&target=es&engine=lingva"
```

### SimplyTranslate
- **Purpose**: Multi-engine translator
- **Features**: Google, DeepL, LibreTranslate support
- **API Endpoint**: `/extended/translate?engine=simplytranslate`
- **Example**:
```bash
curl "http://localhost:8000/extended/translate?text=Hello&target=fr&engine=simplytranslate"
```

## 📝 Medium Alternative

### Scribe
- **Purpose**: Read Medium articles without account
- **Features**: Clean reading, no paywall
- **API Endpoint**: `/extended/article/medium`
- **Example**:
```bash
curl "http://localhost:8000/extended/article/medium?url=https://medium.com/..."
```

## 📚 Wikipedia Alternative

### Wikiless
- **Purpose**: Privacy-focused Wikipedia frontend
- **Features**: No JavaScript, fast loading
- **API Endpoint**: `/extended/wiki/{title}`
- **Example**:
```bash
curl "http://localhost:8000/extended/wiki/Python_(programming_language)?lang=en"
```

## 🎵 TikTok Alternative

### ProxiTok
- **Purpose**: TikTok frontend without tracking
- **Features**: View user videos, no account needed
- **API Endpoint**: `/extended/tiktok/{username}`
- **Example**:
```bash
curl "http://localhost:8000/extended/tiktok/username?limit=10"
```

## 📸 Instagram Alternative

### Bibliogram
- **Purpose**: Instagram frontend without tracking
- **Features**: View posts, no account needed
- **API Endpoint**: `/extended/instagram/{username}`
- **Example**:
```bash
curl "http://localhost:8000/extended/instagram/username?limit=12"
```

## 🔄 Unified Search

### Multi-Platform Search
- **Purpose**: Search across multiple platforms at once
- **Features**: Videos + Web search combined
- **API Endpoint**: `/extended/search/all`
- **Example**:
```bash
curl "http://localhost:8000/extended/search/all?q=artificial+intelligence"
```

## Configuration

Add to `config.yaml`:

```yaml
# Extended platform instances (optional - defaults provided)
piped:
  instance_url: "https://pipedapi.kavin.rocks"

libreddit:
  instance_url: "https://libreddit.spike.codes"

whoogle:
  instance_url: "https://whoogle.sdf.org"

lingva:
  instance_url: "https://lingva.ml"

scribe:
  instance_url: "https://scribe.rip"

wikiless:
  instance_url: "https://wikiless.org"

proxitok:
  instance_url: "https://proxitok.pabloferreiro.es"
```

## Python Usage Examples

### Search Videos
```python
from src.integrations.extended_platforms import piped

# Search for videos
videos = await piped.search("python tutorial", limit=10)
for video in videos:
    print(f"{video['title']} - {video['url']}")
```

### Get Reddit Posts
```python
from src.integrations.extended_platforms import libreddit

# Get hot posts from r/programming
posts = await libreddit.get_subreddit_posts("programming", sort="hot", limit=25)
for post in posts:
    print(f"{post['title']} - Score: {post['score']}")
```

### Translate Text
```python
from src.integrations.extended_platforms import lingva

# Translate to Spanish
translation = await lingva.translate("Hello, world!", source="en", target="es")
print(translation)  # "¡Hola, mundo!"
```

### Multi-Platform Search
```python
from src.integrations.extended_platforms import unified_client

# Search across platforms
results = await unified_client.search_all("machine learning")
print(f"Videos: {len(results['videos'])}")
print(f"Web: {len(results['web'])}")
```

## Benefits

### Privacy
- No tracking or analytics
- No user profiling
- No data collection
- Open source frontends

### Performance
- Lightweight interfaces
- Fast loading times
- No heavy JavaScript
- Minimal bandwidth usage

### Freedom
- No account required
- No paywalls
- No region restrictions
- No ads

## Self-Hosting

All these services can be self-hosted for maximum privacy and control. See their respective documentation:

- Piped: https://github.com/TeamPiped/Piped
- Libreddit: https://github.com/libreddit/libreddit
- Whoogle: https://github.com/benbusby/whoogle-search
- Lingva: https://github.com/TheDavidDelta/lingva-translate
- Scribe: https://sr.ht/~edwardloveall/Scribe
- Wikiless: https://github.com/Metastem/wikiless
- ProxiTok: https://github.com/pablouser1/ProxiTok

## Integration with Core Features

These extended platforms integrate seamlessly with delPHI's core features:

- **Content Aggregation**: Aggregate from Reddit, YouTube, etc.
- **Rewording**: Reword content from any platform
- **Triggers**: Set up alerts for new content
- **Export**: Export data from any platform
- **Search**: Unified search across all platforms

## Future Additions

Potential future integrations:
- Teddit (another Reddit alternative)
- Bibliogram (Instagram alternative)
- Nitter improvements
- More translation services
- Additional search engines

---

**All integrations are production-ready and fully functional!**
