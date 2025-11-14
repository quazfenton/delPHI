#!/usr/bin/env python3
"""
delPHI Basic Usage Examples
Demonstrates core functionality
"""

import asyncio
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.synthesis.reworder import fetch_reword_and_post, ContentStyle, Platform
from src.synthesis.aggregator import scheduled_aggregation
from src.processing.diff_tracker import diff_tracker
from src.ingestion.rss_watcher import rss_watcher
from src.agents.trigger_engine import trigger_engine, TriggerType


async def example_reword():
    """Example: Reword content"""
    print("\n=== Rewording Example ===")
    
    result = await fetch_reword_and_post(
        search_query="artificial intelligence",
        target_style=ContentStyle.EXPLANATORY,
        target_platform=Platform.TWITTER,
        post_immediately=False
    )
    
    print(f"Original: {result['original_content'][:100]}...")
    print(f"Reworded: {result['reworded_content'][:100]}...")
    print(f"Thread parts: {len(result['thread_parts'])}")


async def example_aggregate():
    """Example: Aggregate content"""
    print("\n=== Aggregation Example ===")
    
    result = await scheduled_aggregation(
        accounts=["elonmusk", "naval"],
        checkpoint_interval_days=2,
        num_topics=2,
        auto_post=False
    )
    
    print(f"Status: {result['status']}")
    print(f"Threads created: {result.get('threads_created', 0)}")


async def example_track_profile():
    """Example: Track profile changes"""
    print("\n=== Profile Tracking Example ===")
    
    # Take snapshot
    snapshot = await diff_tracker.snapshot_profile("naval")
    if snapshot:
        print(f"Snapshot taken for @{snapshot.username}")
        print(f"Followers: {snapshot.followers_count}")
    
    # Check for changes
    diff = diff_tracker.detect_profile_changes("naval")
    if diff:
        print(f"Changes detected: {diff.change_count}")
        for field, change in diff.changes.items():
            print(f"  {change['label']}: {change['old']} → {change['new']}")
    else:
        print("No changes detected")


async def example_rss():
    """Example: RSS monitoring"""
    print("\n=== RSS Monitoring Example ===")
    
    # Add feed
    rss_watcher.add_feed("https://news.ycombinator.com/rss")
    
    # Watch feeds
    results = await rss_watcher.watch_feeds()
    print(f"Feeds processed: {len(results)}")
    print(f"New items: {sum(results.values())}")
    
    # Get recent items
    items = rss_watcher.get_recent_items(limit=5)
    for item in items:
        print(f"  - {item.title}")


def example_triggers():
    """Example: Create trigger rules"""
    print("\n=== Trigger Rules Example ===")
    
    # Create follower alert
    rule = trigger_engine.create_rule(
        name="Follower Milestone",
        trigger_type=TriggerType.FOLLOWER_THRESHOLD,
        conditions={'threshold': 10000, 'operator': 'greater_or_equal'},
        actions=[
            {'type': 'log', 'message': 'Reached 10K followers!', 'level': 'info'}
        ]
    )
    
    print(f"Rule created: {rule.name} (ID: {rule.rule_id})")
    
    # List all rules
    rules = trigger_engine.get_rules()
    print(f"Total rules: {len(rules)}")


async def main():
    """Run all examples"""
    print("delPHI Basic Usage Examples")
    print("=" * 50)
    
    # Run examples
    try:
        await example_reword()
    except Exception as e:
        print(f"Reword example failed: {e}")
    
    try:
        await example_aggregate()
    except Exception as e:
        print(f"Aggregate example failed: {e}")
    
    try:
        await example_track_profile()
    except Exception as e:
        print(f"Track example failed: {e}")
    
    try:
        await example_rss()
    except Exception as e:
        print(f"RSS example failed: {e}")
    
    try:
        example_triggers()
    except Exception as e:
        print(f"Trigger example failed: {e}")
    
    print("\n" + "=" * 50)
    print("Examples completed!")


if __name__ == "__main__":
    asyncio.run(main())
