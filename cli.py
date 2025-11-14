#!/usr/bin/env python3
"""
delPHI CLI - Command Line Interface
"""

import sys
import asyncio
import click
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.core.config import config
from src.core.logging import logger


@click.group(invoke_without_command=True)
@click.pass_context
def cli(ctx):
    """delPHI Oracle - Social Media Automation & Information Oracle"""
    if ctx.invoked_subcommand is None:
        # Default: launch frontend
        click.echo("🚀 Starting delPHI Frontend...")
        ctx.invoke(frontend)


@cli.command()
@click.option('--host', default='0.0.0.0', help='Host to bind')
@click.option('--port', default=8000, help='Port to bind')
@click.option('--reload', is_flag=True, help='Enable auto-reload')
def server(host, port, reload):
    """Start API server"""
    import uvicorn
    click.echo(f"🚀 Starting delPHI API on {host}:{port}")
    uvicorn.run("src.api.main:app", host=host, port=port, reload=reload)


@cli.command()
def frontend():
    """Launch interactive frontend (default)"""
    click.clear()
    click.secho("╔═══════════════════════════════════════╗", fg='cyan', bold=True)
    click.secho("║     delPHI Oracle - Frontend          ║", fg='cyan', bold=True)
    click.secho("╚═══════════════════════════════════════╝", fg='cyan', bold=True)
    click.echo()
    
    while True:
        click.echo("\n📋 Main Menu:")
        click.echo("  1. Start API Server")
        click.echo("  2. Reword Content")
        click.echo("  3. Aggregate Content")
        click.echo("  4. Track Profile")
        click.echo("  5. Search Content")
        click.echo("  6. View Stats")
        click.echo("  0. Exit")
        
        choice = click.prompt("\nSelect option", type=int, default=1)
        
        if choice == 0:
            click.echo("👋 Goodbye!")
            break
        elif choice == 1:
            click.echo("\n🚀 Starting API server on http://localhost:8000")
            click.echo("📖 API docs: http://localhost:8000/docs")
            import uvicorn
            uvicorn.run("src.api.main:app", host="0.0.0.0", port=8000)
        elif choice == 2:
            asyncio.run(reword_menu())
        elif choice == 3:
            asyncio.run(aggregate_menu())
        elif choice == 4:
            asyncio.run(track_menu())
        elif choice == 5:
            asyncio.run(search_menu())
        elif choice == 6:
            asyncio.run(stats_menu())


async def reword_menu():
    """Reword content menu"""
    from src.synthesis.reworder import AdvancedReworder, RewordingRequest, ContentStyle, Platform
    
    click.echo("\n✍️  Content Rewording")
    content = click.prompt("Enter content to reword")
    style = click.prompt("Style", type=click.Choice(['explanatory', 'concise', 'engaging']), default='explanatory')
    platform = click.prompt("Platform", type=click.Choice(['twitter', 'mastodon']), default='twitter')
    
    reworder = AdvancedReworder()
    request = RewordingRequest(
        original_content=content,
        target_style=ContentStyle(style),
        target_platform=Platform(platform),
        split_into_thread=True
    )
    
    with click.progressbar(length=1, label='Rewording') as bar:
        result = await reworder.reword_content(request)
        bar.update(1)
    
    click.echo(f"\n✅ Reworded ({len(result.thread_parts)} parts):")
    for i, part in enumerate(result.thread_parts, 1):
        click.echo(f"\n{i}. {part}")


async def aggregate_menu():
    """Aggregate content menu"""
    from src.synthesis.aggregator import scheduled_aggregation
    
    click.echo("\n📊 Content Aggregation")
    accounts = click.prompt("Enter accounts (comma-separated)").split(',')
    accounts = [a.strip() for a in accounts]
    
    with click.progressbar(length=1, label='Aggregating') as bar:
        result = await scheduled_aggregation(accounts, auto_post=False)
        bar.update(1)
    
    click.echo(f"\n✅ Status: {result.get('status')}")
    click.echo(f"📝 Threads created: {result.get('threads_created', 0)}")


async def track_menu():
    """Track profile menu"""
    from src.processing.diff_tracker import diff_tracker
    
    click.echo("\n👤 Profile Tracking")
    username = click.prompt("Enter username")
    
    with click.progressbar(length=1, label='Taking snapshot') as bar:
        snapshot = await diff_tracker.snapshot_profile(username)
        bar.update(1)
    
    if snapshot:
        click.echo(f"\n✅ Snapshot taken for @{username}")
        click.echo(f"Followers: {snapshot.followers_count}")
        click.echo(f"Following: {snapshot.following_count}")
    
    diff = diff_tracker.detect_profile_changes(username)
    if diff:
        click.echo(f"\n🔄 Changes detected: {diff.change_count}")
        for field, change in diff.changes.items():
            click.echo(f"  {change['label']}: {change['old']} → {change['new']}")


async def search_menu():
    """Search menu"""
    from src.search.query_parser import query_parser
    
    click.echo("\n🔍 Search")
    query = click.prompt("Enter search query")
    
    parsed = query_parser.parse(query)
    click.echo(f"\n📋 Query type: {parsed.query_type.value}")
    click.echo(f"Keywords: {', '.join(parsed.keywords)}")
    if parsed.accounts:
        click.echo(f"Accounts: {', '.join(parsed.accounts)}")
    if parsed.sentiment:
        click.echo(f"Sentiment: {parsed.sentiment}")


async def stats_menu():
    """Stats menu"""
    from src.processing.media_collector import media_collector
    from src.ingestion.rss_watcher import rss_watcher
    from src.agents.trigger_engine import trigger_engine
    
    click.echo("\n📊 System Statistics")
    
    media_stats = media_collector.get_media_stats()
    click.echo(f"\n📷 Media: {media_stats['total_items']} items ({media_stats['total_size_mb']} MB)")
    
    rss_stats = rss_watcher.get_feed_stats()
    click.echo(f"📰 RSS: {rss_stats['active_feeds']} feeds, {rss_stats['total_items']} items")
    
    trigger_stats = trigger_engine.get_trigger_stats()
    click.echo(f"⚡ Triggers: {trigger_stats['enabled_rules']} active, {trigger_stats['events_today']} events today")


@cli.command()
@click.argument('content')
@click.option('--style', default='explanatory', help='Rewording style')
@click.option('--platform', default='twitter', help='Target platform')
def reword(content, style, platform):
    """Reword content"""
    from src.synthesis.reworder import AdvancedReworder, RewordingRequest, ContentStyle, Platform
    
    async def run():
        reworder = AdvancedReworder()
        request = RewordingRequest(
            original_content=content,
            target_style=ContentStyle(style),
            target_platform=Platform(platform),
            split_into_thread=True
        )
        result = await reworder.reword_content(request)
        for i, part in enumerate(result.thread_parts, 1):
            click.echo(f"{i}. {part}")
    
    asyncio.run(run())


@cli.command()
@click.argument('accounts', nargs=-1)
@click.option('--days', default=2, help='Checkpoint interval days')
def aggregate(accounts, days):
    """Aggregate content from accounts"""
    from src.synthesis.aggregator import scheduled_aggregation
    
    async def run():
        result = await scheduled_aggregation(list(accounts), checkpoint_interval_days=days)
        click.echo(f"Status: {result.get('status')}")
        click.echo(f"Threads: {result.get('threads_created', 0)}")
    
    asyncio.run(run())


@cli.command()
@click.argument('username')
def track(username):
    """Track profile changes"""
    from src.processing.diff_tracker import diff_tracker
    
    async def run():
        snapshot = await diff_tracker.snapshot_profile(username)
        if snapshot:
            click.echo(f"Snapshot: @{username}")
            click.echo(f"Followers: {snapshot.followers_count}")
        
        diff = diff_tracker.detect_profile_changes(username)
        if diff:
            click.echo(f"Changes: {diff.change_count}")
    
    asyncio.run(run())


@cli.command()
@click.argument('query')
def search(query):
    """Search with natural language"""
    from src.search.query_parser import query_parser
    
    parsed = query_parser.parse(query)
    click.echo(f"Type: {parsed.query_type.value}")
    click.echo(f"Keywords: {', '.join(parsed.keywords)}")


@cli.command()
def stats():
    """Show system statistics"""
    asyncio.run(stats_menu())


if __name__ == '__main__':
    cli()
