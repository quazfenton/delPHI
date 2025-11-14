# delPHI - Advanced Social Media Automation & Information Oracle

A modular, production-ready system for social media automation, content aggregation, and information synthesis using open-source clients and APIs.

## 🚀 Quick Start

### Interactive CLI (Easiest Way)
```bash
# Launch interactive frontend (default)
python cli.py

# Or use direct commands
python cli.py server              # Start API server
python cli.py reword "text"       # Reword content
python cli.py aggregate user1 user2  # Aggregate content
python cli.py track username      # Track profile
python cli.py search "query"      # Search
python cli.py stats               # View statistics
```

### API Server
```bash
python cli.py server --port 8000
# Access at http://localhost:8000
# Docs at http://localhost:8000/docs
```

## 🎯 Overview

delPHI is a comprehensive platform that:
- **Aggregates** content from multiple social media sources (Twitter/X via Nitter, RSS feeds, local files)
- **Processes** and analyzes content using NLP, topic modeling, and sentiment analysis
- **Synthesizes** intelligent summaries and explanatory threads
- **Automates** posting, monitoring, and alerting based on configurable rules
- **Tracks** changes in profiles, posts, and engagement over time
- **Exports** data in multiple formats for analysis and portability

## 🏗️ Architecture

```
delPHI/
├── src/
│   ├── core/              # Core configuration and logging
│   ├── ingestion/         # Data collection (Nitter, RSS, files)
│   ├── storage/           # SQLite and Redis management
│   ├── processing/        # Text processing, media handling, analysis
│   ├── synthesis/         # Content rewording and aggregation
│   ├── agents/            # Automation and triggers
│   ├── search/            # Query parsing and search (TODO)
│   ├── integrations/      # Multi-platform posting (TODO)
│   └── api/               # FastAPI endpoints (TODO)
├── data/                  # SQLite databases
├── media/                 # Downloaded media files
├── exports/               # Exported data files
├── logs/                  # Application logs
└── config.yaml            # Configuration file
```

## ✨ Completed Modules

### 1. Content Rewording & Thread Generation (`reworder.py`)
- AI-powered content transformation using OpenAI GPT
- Multiple writing styles: explanatory, concise, engaging, professional, casual, technical, narrative
- Platform-specific adaptation: Twitter (280 chars), Mastodon (500 chars), LinkedIn, Reddit, Blog
- Intelligent thread splitting with proper numbering
- Direct posting to Twitter and Mastodon
- Scheduled topic-based posting

**Example Usage:**
```python
from src.synthesis.reworder import fetch_reword_and_post, ContentStyle, Platform

# Fetch a tweet, reword it, and post as explanatory thread
result = await fetch_reword_and_post(
    tweet_id="1234567890",
    target_style=ContentStyle.EXPLANATORY,
    target_platform=Platform.TWITTER,
    post_immediately=True
)
```

### 2. Multi-Account Content Aggregator (`aggregator.py`)
- Gathers posts from multiple accounts with checkpoint tracking
- TF-IDF and LDA topic extraction
- Intelligent clustering with engagement scoring
- Automated thread synthesis from top topics
- Configurable aggregation intervals (e.g., every 2 days)

**Example Usage:**
```python
from src.synthesis.aggregator import scheduled_aggregation, Platform

# Aggregate from accounts every 2 days, auto-post top topic
result = await scheduled_aggregation(
    accounts=["elonmusk", "naval", "paulg"],
    checkpoint_interval_days=2,
    num_topics=3,
    auto_post=True,
    platform=Platform.TWITTER
)
```

### 3. Media Collector (`media_collector.py`)
- Downloads images and videos from profiles
- Automatic thumbnail generation
- Image analysis (dimensions, format, size)
- SQLite storage with metadata
- Collection creation and curation

**Example Usage:**
```python
from src.processing.media_collector import collect_profile_media

# Collect all media from a profile
media_items = await collect_profile_media("username", max_posts=20)
print(f"Collected {len(media_items)} media items")
```

### 4. RSS Feed Watcher (`rss_watcher.py`)
- Auto-discovers RSS feeds from webpages
- Monitors multiple feeds concurrently
- Deduplication and categorization
- Feed health tracking

**Example Usage:**
```python
from src.ingestion.rss_watcher import rss_watcher

# Discover and add feeds
feeds = await rss_watcher.discover_feeds("https://example.com")
for feed_url in feeds:
    rss_watcher.add_feed(feed_url)

# Watch all active feeds
results = await rss_watcher.watch_feeds()
```

### 5. File Ingester (`file_ingester.py`)
- Supports PDF, CSV, JSON, TXT, MD, LOG files
- PDF text extraction with metadata
- CSV parsing with pandas
- Directory ingestion (recursive)

**Example Usage:**
```python
from src.processing.file_ingester import file_ingester

# Ingest a single file
file_data = await file_ingester.ingest_file("document.pdf")

# Ingest entire directory
files = await file_ingester.ingest_directory("./documents", recursive=True)
```

### 6. Diff Tracker (`diff_tracker.py`)
- Profile snapshot system
- Change detection for followers, bio, verification status
- Post tracking (including deletions)
- Historical comparison

**Example Usage:**
```python
from src.processing.diff_tracker import diff_tracker

# Take profile snapshot
snapshot = await diff_tracker.snapshot_profile("username")

# Detect changes
diff = diff_tracker.detect_profile_changes("username")
if diff:
    print(f"Changes detected: {diff.changes}")
```

### 7. Export Engine (`export_engine.py`)
- JSON, JSONL, CSV, Markdown, HTML, Parquet formats
- Batch export to multiple formats
- Export job tracking

**Example Usage:**
```python
from src.processing.export_engine import export_engine

# Export data to multiple formats
data = [{"id": 1, "text": "Hello"}, {"id": 2, "text": "World"}]
jobs = await export_engine.export_multi_format(
    data,
    formats=['json', 'csv', 'markdown'],
    base_name='my_export'
)
```

### 8. Trigger Engine (`trigger_engine.py`)
- Rule-based automation
- Multiple trigger types: profile changes, follower thresholds, engagement spikes, keyword matching, RSS items, scheduled, custom
- Action handlers: log, webhook, email, post thread, store data, custom
- Event history and statistics

**Example Usage:**
```python
from src.agents.trigger_engine import trigger_engine, TriggerType

# Create follower threshold alert
rule = trigger_engine.create_rule(
    name="Follower Milestone",
    trigger_type=TriggerType.FOLLOWER_THRESHOLD,
    conditions={'threshold': 10000, 'operator': 'greater_or_equal'},
    actions=[
        {'type': 'log', 'message': 'Reached 10K followers!'},
        {'type': 'webhook', 'url': 'https://hooks.slack.com/...'}
    ]
)

# Check and trigger
events = await trigger_engine.check_and_trigger(
    TriggerType.FOLLOWER_THRESHOLD,
    {'followers_count': 10500}
)
```

## 🔧 Configuration

Edit `config.yaml`:

```yaml
# API Keys
api_keys:
  openai: "sk-..."
  twitter_bearer: "..."
  twitter_consumer_key: "..."
  twitter_consumer_secret: "..."
  twitter_access_token: "..."
  twitter_access_secret: "..."
  mastodon_access_token: "..."

# Nitter Instances
nitter:
  instances:
    - "https://nitter.net"
    - "https://nitter.it"
  max_retries: 3
  timeout: 10

# Storage
storage:
  sqlite_db: "data/delphi.db"
  redis_url: "redis://localhost:6379/0"

# Directories
media_dir: "media"
export_dir: "exports"
log_dir: "logs"

# Processing
processing:
  embedding_model: "sentence-transformers/all-MiniLM-L6-v2"
  batch_size: 32
```

## 📦 Installation

```bash
# Clone repository
git clone <repository-url>
cd delPHI

# Install dependencies
pip install -r requirements.txt

# Optional: Install additional dependencies
pip install PyPDF2 pandas pyarrow playwright

# For Playwright (browser automation)
playwright install chromium
```

## 🚀 Quick Start

### 1. Basic Content Aggregation

```python
import asyncio
from src.synthesis.aggregator import content_aggregator, AggregationConfig, ContentStyle, Platform

async def main():
    config = AggregationConfig(
        accounts=["elonmusk", "naval"],
        posts_per_account=10,
        checkpoint_interval_days=1,
        num_topics=2,
        target_style=ContentStyle.EXPLANATORY,
        target_platform=Platform.TWITTER,
        auto_post=False
    )
    
    result = await content_aggregator.aggregate_and_synthesize(config)
    print(f"Status: {result['status']}")
    print(f"Threads created: {result['threads_created']}")
    
    for thread in result['threads']:
        print(f"\nTopic: {', '.join(thread['keywords'][:5])}")
        print(f"Thread parts: {len(thread['thread_parts'])}")

asyncio.run(main())
```

### 2. Monitor Profile Changes

```python
import asyncio
from src.processing.diff_tracker import scheduled_profile_tracking

async def main():
    result = await scheduled_profile_tracking(
        usernames=["elonmusk", "naval", "paulg"],
        interval_hours=24
    )
    
    print(f"Snapshots created: {result['snapshots_created']}")
    print(f"Changes detected: {result['changes_detected']}")
    
    for profile in result['profiles_tracked']:
        print(f"\n{profile['username']}: {profile['change_count']} changes")
        for field, change in profile['changes'].items():
            print(f"  {change['label']}: {change['old']} → {change['new']}")

asyncio.run(main())
```

### 3. RSS Feed Monitoring

```python
import asyncio
from src.ingestion.rss_watcher import scheduled_rss_watch

async def main():
    # Add feeds first
    from src.ingestion.rss_watcher import rss_watcher
    rss_watcher.add_feed("https://news.ycombinator.com/rss")
    rss_watcher.add_feed("https://www.reddit.com/r/programming/.rss")
    
    # Watch feeds
    result = await scheduled_rss_watch()
    print(f"Feeds processed: {result['feeds_processed']}")
    print(f"New items: {result['new_items']}")

asyncio.run(main())
```

## 🔄 Scheduled Automation

Use cron or cloud schedulers to run periodic tasks:

### Cron Examples

```bash
# Aggregate content every 2 days at 9 AM
0 9 */2 * * cd /path/to/delPHI && python -c "import asyncio; from src.synthesis.aggregator import scheduled_aggregation; asyncio.run(scheduled_aggregation(['account1', 'account2'], auto_post=True))"

# Track profiles daily at midnight
0 0 * * * cd /path/to/delPHI && python -c "import asyncio; from src.processing.diff_tracker import scheduled_profile_tracking; asyncio.run(scheduled_profile_tracking(['account1', 'account2']))"

# Watch RSS feeds every hour
0 * * * * cd /path/to/delPHI && python -c "import asyncio; from src.ingestion.rss_watcher import scheduled_rss_watch; asyncio.run(scheduled_rss_watch())"
```

### Google Cloud Functions

```python
# functions/main.py
import functions_framework
from src.synthesis.aggregator import scheduled_aggregation

@functions_framework.http
def aggregate_content(request):
    import asyncio
    result = asyncio.run(scheduled_aggregation(
        accounts=['account1', 'account2'],
        auto_post=True
    ))
    return result
```

## 📊 Data Flow

```
┌─────────────────┐
│  Data Sources   │
│  - Nitter       │
│  - RSS Feeds    │
│  - Local Files  │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│   Ingestion     │
│  - Fetch        │
│  - Normalize    │
│  - Deduplicate  │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│    Storage      │
│  - SQLite       │
│  - Redis Cache  │
│  - Media Files  │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│   Processing    │
│  - NLP          │
│  - Topic Model  │
│  - Clustering   │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│   Synthesis     │
│  - Reword       │
│  - Aggregate    │
│  - Generate     │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│    Actions      │
│  - Post         │
│  - Alert        │
│  - Export       │
└─────────────────┘
```

## 🛠️ Development

### Running Tests

```bash
pytest tests/
```

### Code Structure

- **Core**: Configuration, logging, error handling
- **Ingestion**: Data collection from various sources
- **Storage**: Database and cache management
- **Processing**: Text analysis, media handling, change tracking
- **Synthesis**: Content transformation and aggregation
- **Agents**: Automation, triggers, and actions
- **Integrations**: Multi-platform posting (TODO)
- **API**: REST endpoints (TODO)

## 🔐 Security

- API keys stored in `config.yaml` (add to `.gitignore`)
- No PII storage by default
- Rate limiting on external API calls
- Configurable retry logic with exponential backoff

## 📈 Performance

- Async/await for concurrent operations
- Redis caching for frequently accessed data
- SQLite with proper indexing
- Batch processing for large datasets
- Configurable batch sizes and timeouts

## 🤝 Contributing

This is a personal project, but suggestions and improvements are welcome!

## 📝 License

[Your License Here]

## 🙏 Acknowledgments

- **Nitter**: Privacy-focused Twitter frontend
- **OpenAI**: GPT models for content rewording
- **scikit-learn**: Topic modeling and clustering
- **FastAPI**: Modern web framework (for upcoming API)
- **SQLite**: Lightweight database
- **Redis**: Caching layer

## 📚 Documentation

See `delPHI.md` for detailed technical specifications and implementation notes.

## 🐛 Known Issues

- Nitter instances may have varying availability
- Some PDF extraction may be incomplete for complex layouts
- Rate limits apply to Twitter API fallback

## 🗺️ Roadmap

- [ ] Playwright crawler for Nitter fallback
- [ ] Multi-platform integrations (Pixelfed, Lemmy, Invidious)
- [ ] Search module with query parser
- [ ] FastAPI REST endpoints
- [ ] Web dashboard UI
- [ ] Docker containerization
- [ ] Kubernetes deployment configs

## 💬 Support

For issues or questions, please open an issue on GitHub.

---

**Built with ❤️ for the open web**
