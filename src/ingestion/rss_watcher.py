"""
delPHI Oracle - RSS Feed Watcher
Auto-discovers and monitors RSS feeds for content aggregation
"""

import asyncio
from typing import List, Dict, Optional, Any
from datetime import datetime, timedelta
from dataclasses import dataclass
import hashlib
import json

import feedparser
import httpx
from bs4 import BeautifulSoup

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.sqlite_manager import sqlite_manager


@dataclass
class RSSFeed:
    """Represents an RSS feed"""
    url: str
    title: Optional[str]
    description: Optional[str]
    last_checked: datetime
    last_updated: Optional[datetime]
    item_count: int
    status: str  # 'active', 'inactive', 'error'
    error_count: int


@dataclass
class RSSItem:
    """Represents an RSS feed item"""
    id: str
    feed_url: str
    title: str
    link: str
    published: Optional[datetime]
    content: str
    author: Optional[str]
    categories: List[str]
    collected_at: datetime


class RSSWatcher:
    """Watches and aggregates content from RSS feeds"""
    
    def __init__(self):
        self.feeds_table = "rss_feeds"
        self.items_table = "rss_items"
        self._ensure_tables()
    
    def _ensure_tables(self):
        """Create RSS tables if they don't exist"""
        
        # Feeds table
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.feeds_table} (
                url TEXT PRIMARY KEY,
                title TEXT,
                description TEXT,
                last_checked TEXT NOT NULL,
                last_updated TEXT,
                item_count INTEGER DEFAULT 0,
                status TEXT DEFAULT 'active',
                error_count INTEGER DEFAULT 0,
                metadata TEXT
            )
        """)
        
        # Items table
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.items_table} (
                id TEXT PRIMARY KEY,
                feed_url TEXT NOT NULL,
                title TEXT,
                link TEXT NOT NULL,
                published TEXT,
                content TEXT,
                author TEXT,
                categories TEXT,
                collected_at TEXT NOT NULL,
                FOREIGN KEY (feed_url) REFERENCES {self.feeds_table}(url)
            )
        """)
        
        # Create indexes
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_rss_feed ON {self.items_table}(feed_url)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_rss_published ON {self.items_table}(published)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_rss_collected ON {self.items_table}(collected_at)"
        )
    
    def _generate_item_id(self, feed_url: str, link: str, title: str) -> str:
        """Generate unique ID for RSS item"""
        key = f"{feed_url}|{link}|{title}"
        return hashlib.sha256(key.encode()).hexdigest()[:16]
    
    @monitor_performance("discover_feeds")
    async def discover_feeds(self, page_url: str) -> List[str]:
        """Auto-discover RSS feeds from a webpage"""
        
        discovered_feeds = []
        
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
                response = await client.get(page_url)
                
                if response.status_code != 200:
                    logger.warning("Feed discovery failed", 
                                 url=page_url, 
                                 status_code=response.status_code)
                    return []
                
                soup = BeautifulSoup(response.text, 'html.parser')
                
                # Look for RSS/Atom link tags
                feed_links = soup.find_all('link', type=lambda x: x and ('rss' in x.lower() or 'atom' in x.lower()))
                
                for link in feed_links:
                    href = link.get('href')
                    if href:
                        # Make absolute URL if relative
                        if href.startswith('/'):
                            from urllib.parse import urljoin
                            href = urljoin(page_url, href)
                        discovered_feeds.append(href)
                
                # Also check for common feed URLs
                common_paths = ['/feed', '/rss', '/atom.xml', '/feed.xml', '/rss.xml']
                base_url = page_url.rstrip('/')
                
                for path in common_paths:
                    test_url = base_url + path
                    try:
                        test_response = await client.head(test_url, timeout=5)
                        if test_response.status_code == 200:
                            discovered_feeds.append(test_url)
                    except:
                        pass
                
                logger.info("Feed discovery completed", 
                          page_url=page_url,
                          feeds_found=len(discovered_feeds))
                
                return list(set(discovered_feeds))  # Remove duplicates
                
        except Exception as e:
            logger.error("Feed discovery error", url=page_url, error=str(e))
            return []
    
    def add_feed(self, url: str, title: Optional[str] = None, 
                description: Optional[str] = None) -> bool:
        """Add a feed to watch list"""
        
        try:
            now = datetime.utcnow().isoformat()
            
            sqlite_manager.execute(f"""
                INSERT OR IGNORE INTO {self.feeds_table}
                (url, title, description, last_checked, status)
                VALUES (?, ?, ?, ?, 'active')
            """, (url, title, description, now))
            
            logger.info("Feed added", url=url)
            return True
            
        except Exception as e:
            logger.error("Failed to add feed", url=url, error=str(e))
            return False
    
    @monitor_performance("fetch_feed")
    async def fetch_feed(self, url: str) -> Optional[feedparser.FeedParserDict]:
        """Fetch and parse RSS feed"""
        
        try:
            # Use asyncio to run feedparser in thread pool
            feed = await asyncio.to_thread(feedparser.parse, url)
            
            if feed.bozo:  # Feed has errors
                logger.warning("Feed parsing had errors", 
                             url=url, 
                             error=str(feed.bozo_exception))
            
            return feed
            
        except Exception as e:
            logger.error("Feed fetch failed", url=url, error=str(e))
            return None
    
    @monitor_performance("process_feed")
    async def process_feed(self, url: str) -> int:
        """Process a feed and collect new items"""
        
        feed = await self.fetch_feed(url)
        
        if not feed or not feed.entries:
            # Update feed status
            sqlite_manager.execute(f"""
                UPDATE {self.feeds_table}
                SET last_checked = ?, error_count = error_count + 1, status = 'error'
                WHERE url = ?
            """, (datetime.utcnow().isoformat(), url))
            return 0
        
        # Update feed metadata
        feed_title = feed.feed.get('title', '')
        feed_description = feed.feed.get('description', '')
        feed_updated = feed.feed.get('updated_parsed')
        
        if feed_updated:
            feed_updated = datetime(*feed_updated[:6]).isoformat()
        
        sqlite_manager.execute(f"""
            UPDATE {self.feeds_table}
            SET title = ?, description = ?, last_checked = ?, 
                last_updated = ?, error_count = 0, status = 'active'
            WHERE url = ?
        """, (feed_title, feed_description, datetime.utcnow().isoformat(), 
              feed_updated, url))
        
        # Process entries
        new_items = 0
        
        for entry in feed.entries:
            try:
                # Extract entry data
                title = entry.get('title', '')
                link = entry.get('link', '')
                
                if not link:
                    continue
                
                item_id = self._generate_item_id(url, link, title)
                
                # Check if already exists
                existing = sqlite_manager.fetch_one(
                    f"SELECT 1 FROM {self.items_table} WHERE id = ?",
                    (item_id,)
                )
                
                if existing:
                    continue
                
                # Parse published date
                published = entry.get('published_parsed')
                if published:
                    published = datetime(*published[:6]).isoformat()
                
                # Extract content
                content = ''
                if 'content' in entry:
                    content = entry.content[0].value
                elif 'summary' in entry:
                    content = entry.summary
                elif 'description' in entry:
                    content = entry.description
                
                # Clean HTML from content
                if content:
                    soup = BeautifulSoup(content, 'html.parser')
                    content = soup.get_text()[:1000]  # Limit to 1000 chars
                
                # Extract author
                author = entry.get('author', '')
                
                # Extract categories/tags
                categories = []
                if 'tags' in entry:
                    categories = [tag.term for tag in entry.tags]
                
                # Store item
                sqlite_manager.execute(f"""
                    INSERT INTO {self.items_table}
                    (id, feed_url, title, link, published, content, author, categories, collected_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    item_id,
                    url,
                    title,
                    link,
                    published,
                    content,
                    author,
                    json.dumps(categories),
                    datetime.utcnow().isoformat()
                ))
                
                new_items += 1
                
            except Exception as e:
                logger.warning("Failed to process feed entry", 
                             feed_url=url, 
                             error=str(e))
        
        # Update item count
        sqlite_manager.execute(f"""
            UPDATE {self.feeds_table}
            SET item_count = item_count + ?
            WHERE url = ?
        """, (new_items, url))
        
        logger.info("Feed processed", 
                   url=url,
                   new_items=new_items,
                   total_entries=len(feed.entries))
        
        return new_items
    
    async def watch_feeds(self, feed_urls: Optional[List[str]] = None) -> Dict[str, int]:
        """Watch multiple feeds and collect new items"""
        
        if feed_urls is None:
            # Get all active feeds from database
            rows = sqlite_manager.fetch_all(
                f"SELECT url FROM {self.feeds_table} WHERE status = 'active'"
            )
            feed_urls = [row[0] for row in rows]
        
        if not feed_urls:
            logger.warning("No feeds to watch")
            return {}
        
        # Process feeds concurrently
        tasks = [self.process_feed(url) for url in feed_urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Compile results
        feed_results = {}
        for url, result in zip(feed_urls, results):
            if isinstance(result, Exception):
                logger.error("Feed processing failed", url=url, error=str(result))
                feed_results[url] = 0
            else:
                feed_results[url] = result
        
        total_new = sum(feed_results.values())
        logger.info("Feed watching completed", 
                   feeds_processed=len(feed_urls),
                   total_new_items=total_new)
        
        return feed_results
    
    def get_recent_items(self, limit: int = 50, 
                        feed_url: Optional[str] = None,
                        since: Optional[datetime] = None) -> List[RSSItem]:
        """Get recent RSS items"""
        
        conditions = []
        params = []
        
        if feed_url:
            conditions.append("feed_url = ?")
            params.append(feed_url)
        
        if since:
            conditions.append("collected_at > ?")
            params.append(since.isoformat())
        
        where_clause = " AND ".join(conditions) if conditions else "1=1"
        
        query = f"""
            SELECT * FROM {self.items_table}
            WHERE {where_clause}
            ORDER BY collected_at DESC
            LIMIT ?
        """
        params.append(limit)
        
        rows = sqlite_manager.fetch_all(query, tuple(params))
        
        items = []
        for row in rows:
            item = RSSItem(
                id=row[0],
                feed_url=row[1],
                title=row[2],
                link=row[3],
                published=datetime.fromisoformat(row[4]) if row[4] else None,
                content=row[5],
                author=row[6],
                categories=json.loads(row[7]) if row[7] else [],
                collected_at=datetime.fromisoformat(row[8])
            )
            items.append(item)
        
        return items
    
    def get_feeds(self, status: Optional[str] = None) -> List[RSSFeed]:
        """Get list of feeds"""
        
        if status:
            query = f"SELECT * FROM {self.feeds_table} WHERE status = ?"
            rows = sqlite_manager.fetch_all(query, (status,))
        else:
            query = f"SELECT * FROM {self.feeds_table}"
            rows = sqlite_manager.fetch_all(query)
        
        feeds = []
        for row in rows:
            feed = RSSFeed(
                url=row[0],
                title=row[1],
                description=row[2],
                last_checked=datetime.fromisoformat(row[3]),
                last_updated=datetime.fromisoformat(row[4]) if row[4] else None,
                item_count=row[5],
                status=row[6],
                error_count=row[7]
            )
            feeds.append(feed)
        
        return feeds
    
    def get_feed_stats(self) -> Dict[str, Any]:
        """Get statistics about RSS feeds"""
        
        total_feeds = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.feeds_table}"
        )[0]
        
        active_feeds = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.feeds_table} WHERE status = 'active'"
        )[0]
        
        total_items = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.items_table}"
        )[0]
        
        items_today = sqlite_manager.fetch_one(
            f"""SELECT COUNT(*) FROM {self.items_table}
               WHERE collected_at > ?""",
            ((datetime.utcnow() - timedelta(days=1)).isoformat(),)
        )[0]
        
        return {
            'total_feeds': total_feeds,
            'active_feeds': active_feeds,
            'total_items': total_items,
            'items_collected_today': items_today
        }
    
    async def discover_and_add_feeds(self, page_urls: List[str]) -> int:
        """Discover feeds from pages and add them"""
        
        total_added = 0
        
        for page_url in page_urls:
            feeds = await self.discover_feeds(page_url)
            
            for feed_url in feeds:
                if self.add_feed(feed_url):
                    total_added += 1
        
        logger.info("Feed discovery and addition completed", 
                   pages_scanned=len(page_urls),
                   feeds_added=total_added)
        
        return total_added


# Scheduled RSS watching function
async def scheduled_rss_watch(feed_urls: Optional[List[str]] = None) -> Dict[str, Any]:
    """Run scheduled RSS feed watching - for cron/cloud scheduler"""
    
    watcher = RSSWatcher()
    
    try:
        results = await watcher.watch_feeds(feed_urls)
        stats = watcher.get_feed_stats()
        
        return {
            'success': True,
            'feeds_processed': len(results),
            'new_items': sum(results.values()),
            'stats': stats
        }
    except Exception as e:
        logger.error("Scheduled RSS watch failed", error=str(e))
        return {
            'success': False,
            'error': str(e)
        }


# Export instance
rss_watcher = RSSWatcher()
