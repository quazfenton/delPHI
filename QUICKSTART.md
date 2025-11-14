# delPHI Quick Start Guide

## Installation

```bash
# Clone and setup
git clone <repository-url>
cd delPHI
chmod +x scripts/setup.sh cli.py
./scripts/setup.sh
```

## Quick Start - CLI (Easiest)

### Interactive Frontend (Default)
```bash
# Just run without arguments - launches interactive menu
python cli.py

# Or explicitly
python cli.py frontend
```

### Direct Commands
```bash
# Start API server
python cli.py server

# Reword content
python cli.py reword "Your text here" --style explanatory --platform twitter

# Aggregate from accounts
python cli.py aggregate elonmusk naval --days 2

# Track profile
python cli.py track username

# Search
python cli.py search "AI news from @elonmusk last week"

# View stats
python cli.py stats
```

## Configuration

Edit `config.yaml`:

```yaml
api_keys:
  openai: "sk-your-key"
  twitter_bearer: "your-token"
  mastodon_access_token: "your-token"

nitter:
  instances:
    - "https://nitter.net"
```

## Run API Server

```bash
python scripts/run_server.py
```

API will be available at `http://localhost:8000`

## Quick Examples

### 1. Reword Content

```python
import asyncio
from src.synthesis.reworder import fetch_reword_and_post, ContentStyle, Platform

async def main():
    result = await fetch_reword_and_post(
        search_query="AI news",
        target_style=ContentStyle.EXPLANATORY,
        target_platform=Platform.TWITTER,
        post_immediately=False
    )
    print(result['thread_parts'])

asyncio.run(main())
```

### 2. Aggregate Content

```python
import asyncio
from src.synthesis.aggregator import scheduled_aggregation

async def main():
    result = await scheduled_aggregation(
        accounts=["elonmusk", "naval"],
        checkpoint_interval_days=2,
        num_topics=3,
        auto_post=False
    )
    print(f"Threads created: {result['threads_created']}")

asyncio.run(main())
```

### 3. Track Profile Changes

```python
import asyncio
from src.processing.diff_tracker import diff_tracker

async def main():
    # Take snapshot
    await diff_tracker.snapshot_profile("username")
    
    # Later, detect changes
    diff = diff_tracker.detect_profile_changes("username")
    if diff:
        print(f"Changes: {diff.changes}")

asyncio.run(main())
```

### 4. Monitor RSS Feeds

```python
import asyncio
from src.ingestion.rss_watcher import rss_watcher

async def main():
    # Add feed
    rss_watcher.add_feed("https://news.ycombinator.com/rss")
    
    # Watch feeds
    results = await rss_watcher.watch_feeds()
    print(f"New items: {sum(results.values())}")

asyncio.run(main())
```

### 5. Create Triggers

```python
from src.agents.trigger_engine import trigger_engine, TriggerType

# Create follower alert
rule = trigger_engine.create_rule(
    name="10K Followers",
    trigger_type=TriggerType.FOLLOWER_THRESHOLD,
    conditions={'threshold': 10000, 'operator': 'greater_or_equal'},
    actions=[
        {'type': 'log', 'message': 'Milestone reached!'},
        {'type': 'webhook', 'url': 'https://hooks.slack.com/...'}
    ]
)
```

## API Usage

### Reword Content
```bash
curl -X POST http://localhost:8000/reword \
  -H "Content-Type: application/json" \
  -d '{"content": "Your text here", "style": "explanatory", "platform": "twitter"}'
```

### Start Aggregation
```bash
curl -X POST http://localhost:8000/aggregate \
  -H "Content-Type: application/json" \
  -d '{"accounts": ["elonmusk", "naval"], "interval_days": 2, "num_topics": 3}'
```

### Track Profile
```bash
curl -X POST http://localhost:8000/track/username
```

### Get Profile Changes
```bash
curl http://localhost:8000/diff/username
```

### Search
```bash
curl "http://localhost:8000/search?q=AI+ethics+from+@elonmusk+last+week"
```

### Get Stats
```bash
curl http://localhost:8000/stats
```

## Scheduled Tasks (Cron)

```bash
# Aggregate every 2 days at 9 AM
0 9 */2 * * cd /path/to/delPHI && python -c "import asyncio; from src.synthesis.aggregator import scheduled_aggregation; asyncio.run(scheduled_aggregation(['account1', 'account2']))"

# Track profiles daily
0 0 * * * cd /path/to/delPHI && python -c "import asyncio; from src.processing.diff_tracker import scheduled_profile_tracking; asyncio.run(scheduled_profile_tracking(['account1']))"

# Watch RSS hourly
0 * * * * cd /path/to/delPHI && python -c "import asyncio; from src.ingestion.rss_watcher import scheduled_rss_watch; asyncio.run(scheduled_rss_watch())"
```

## Troubleshooting

### Nitter Not Working
- Try different instances in `config.yaml`
- Use Playwright fallback: `from src.ingestion.playwright_crawler import crawl_profile_fallback`

### Database Issues
- Delete `data/delphi.db` and restart to reinitialize

### API Errors
- Check logs in `logs/` directory
- Verify API keys in `config.yaml`

## Next Steps

- Read full documentation in `README.md`
- Explore technical details in `delPHI.md`
- Check example scripts in `examples/` (if available)
- Join community discussions

## Support

For issues, open a GitHub issue or check the documentation.
