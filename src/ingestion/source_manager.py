"""
delPHI Oracle - Multi-Source Ingestion Manager
Coordinates data ingestion from multiple sources including Nitter, RSS, files, and web scraping
"""

import asyncio
import hashlib
from typing import List, Dict, Optional, Any, AsyncGenerator, Union
from datetime import datetime, timedelta
from pathlib import Path
import feedparser
import httpx
from bs4 import BeautifulSoup
import PyPDF2
import csv
from urllib.parse import urljoin, urlparse
import mimetypes

from .nitter_client import nitter_client
from ..core.config import config
from ..core.logging import logger, monitor_performance, ErrorAggregator, IngestionError

class RSSWatcher:
    """Monitors RSS feeds for new content"""
    
    def __init__(self):
        self.watched_feeds = {}
        self.feed_cache = {}
    
    def add_feed(self, url: str, tags: Optional[List[str]] = None):
        """Add RSS feed to watch list"""
        self.watched_feeds[url] = {
            "url": url,
            "tags": tags or [],
            "last_check": datetime.min,
            "last_items": set()
        }
        logger.info("RSS feed added", url=url, tags=tags)
    
    async def discover_feeds(self, page_url: str) -> List[str]:
        """Auto-discover RSS feeds from a webpage"""
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(page_url)
                soup = BeautifulSoup(response.text, "html.parser")
                
                feeds = []
                
                # Look for RSS/Atom links
                for link in soup.find_all("link", type=lambda x: x and ("rss" in x.lower() or "atom" in x.lower())):
                    href = link.get("href")
                    if href:
                        full_url = urljoin(page_url, href)
                        feeds.append(full_url)
                
                # Look for common RSS paths
                common_paths = ["/rss", "/feed", "/rss.xml", "/feed.xml", "/atom.xml"]
                base_url = f"{urlparse(page_url).scheme}://{urlparse(page_url).netloc}"
                
                for path in common_paths:
                    test_url = urljoin(base_url, path)
                    try:
                        test_response = await client.head(test_url)
                        if test_response.status_code == 200:
                            feeds.append(test_url)
                    except:
                        continue
                
                logger.info("RSS feeds discovered", page_url=page_url, feed_count=len(feeds))
                return feeds
                
        except Exception as e:
            logger.error("RSS discovery failed", page_url=page_url, error=str(e))
            return []
    
    def _hash_item(self, entry: Dict, feed_url: str) -> str:
        """Generate unique hash for RSS item"""
        key_parts = [
            feed_url,
            entry.get("link", ""),
            entry.get("title", ""),
            entry.get("published", "")
        ]
        key = "|".join(key_parts)
        return hashlib.sha256(key.encode()).hexdigest()
    
    @monitor_performance("rss_fetch")
    async def fetch_feed(self, url: str) -> List[Dict]:
        """Fetch and parse RSS feed"""
        try:
            # Use cached version if recent
            if url in self.feed_cache:
                cached_data, timestamp = self.feed_cache[url]
                if datetime.utcnow() - timestamp < timedelta(minutes=15):
                    return cached_data
            
            # Fetch feed
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(url)
                feed_data = response.text
            
            # Parse with feedparser
            feed = feedparser.parse(feed_data)
            
            if not feed.entries:
                logger.warning("No entries in RSS feed", url=url)
                return []
            
            # Convert to standard format
            items = []
            feed_info = self.watched_feeds.get(url, {})
            
            for entry in feed.entries:
                item_hash = self._hash_item(entry, url)
                
                # Skip if already processed
                if item_hash in feed_info.get("last_items", set()):
                    continue
                
                item = {
                    "id": item_hash,
                    "source": "rss",
                    "source_url": url,
                    "title": entry.get("title", ""),
                    "content": entry.get("summary", entry.get("description", "")),
                    "link": entry.get("link", ""),
                    "published": entry.get("published", ""),
                    "author": entry.get("author", ""),
                    "tags": feed_info.get("tags", []),
                    "raw": entry
                }
                items.append(item)
            
            # Cache results
            self.feed_cache[url] = (items, datetime.utcnow())
            
            # Update last items
            if url in self.watched_feeds:
                self.watched_feeds[url]["last_items"] = {
                    self._hash_item(entry, url) for entry in feed.entries
                }
                self.watched_feeds[url]["last_check"] = datetime.utcnow()
            
            logger.info("RSS feed fetched", url=url, new_items=len(items))
            return items
            
        except Exception as e:
            logger.error("RSS feed fetch failed", url=url, error=str(e))
            raise IngestionError(f"Failed to fetch RSS feed {url}: {str(e)}")
    
    async def check_all_feeds(self) -> List[Dict]:
        """Check all watched feeds for new content"""
        all_items = []
        error_aggregator = ErrorAggregator("rss_check_all")
        
        tasks = []
        for url in self.watched_feeds.keys():
            tasks.append(self.fetch_feed(url))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        for url, result in zip(self.watched_feeds.keys(), results):
            if isinstance(result, Exception):
                error_aggregator.add_error(result, {"feed_url": url})
            else:
                error_aggregator.add_success()
                all_items.extend(result)
        
        error_aggregator.report()
        return all_items

class FileIngester:
    """Ingests content from various file formats"""
    
    SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf", ".csv", ".json", ".html"}
    
    @monitor_performance("file_ingest")
    def ingest_file(self, file_path: Union[str, Path]) -> Dict:
        """Ingest content from a file"""
        path = Path(file_path)
        
        if not path.exists():
            raise IngestionError(f"File not found: {path}")
        
        if path.suffix.lower() not in self.SUPPORTED_EXTENSIONS:
            raise IngestionError(f"Unsupported file type: {path.suffix}")
        
        try:
            content = self._extract_content(path)
            
            item = {
                "id": hashlib.sha256(str(path).encode()).hexdigest(),
                "source": "file",
                "source_path": str(path),
                "filename": path.name,
                "file_type": path.suffix.lower(),
                "content": content,
                "size": path.stat().st_size,
                "modified": datetime.fromtimestamp(path.stat().st_mtime),
                "tags": ["file", path.suffix.lower()[1:]]  # Remove dot from extension
            }
            
            logger.info("File ingested", 
                       path=str(path), 
                       size=item["size"], 
                       content_length=len(content))
            
            return item
            
        except Exception as e:
            logger.error("File ingestion failed", path=str(path), error=str(e))
            raise IngestionError(f"Failed to ingest file {path}: {str(e)}")
    
    def _extract_content(self, path: Path) -> str:
        """Extract text content from file based on type"""
        extension = path.suffix.lower()
        
        if extension in [".txt", ".md"]:
            return path.read_text(encoding="utf-8", errors="ignore")
        
        elif extension == ".pdf":
            return self._extract_pdf_text(path)
        
        elif extension == ".csv":
            return self._extract_csv_text(path)
        
        elif extension == ".json":
            import json
            data = json.loads(path.read_text(encoding="utf-8"))
            return json.dumps(data, indent=2)
        
        elif extension == ".html":
            html_content = path.read_text(encoding="utf-8", errors="ignore")
            soup = BeautifulSoup(html_content, "html.parser")
            return soup.get_text(separator=" ", strip=True)
        
        else:
            raise IngestionError(f"No extraction method for {extension}")
    
    def _extract_pdf_text(self, path: Path) -> str:
        """Extract text from PDF file"""
        text = ""
        try:
            with open(path, "rb") as file:
                reader = PyPDF2.PdfReader(file)
                for page in reader.pages:
                    text += page.extract_text() + "\n"
        except Exception as e:
            raise IngestionError(f"PDF extraction failed: {str(e)}")
        return text.strip()
    
    def _extract_csv_text(self, path: Path) -> str:
        """Extract text representation from CSV file"""
        try:
            with open(path, newline="", encoding="utf-8") as file:
                # Try to detect delimiter
                sample = file.read(1024)
                file.seek(0)
                
                sniffer = csv.Sniffer()
                delimiter = sniffer.sniff(sample).delimiter
                
                reader = csv.DictReader(file, delimiter=delimiter)
                rows = list(reader)
                
                # Convert to readable text format
                if rows:
                    headers = list(rows[0].keys())
                    text_lines = [f"Headers: {', '.join(headers)}"]
                    
                    for i, row in enumerate(rows[:100]):  # Limit to first 100 rows
                        row_text = " | ".join(f"{k}: {v}" for k, v in row.items())
                        text_lines.append(f"Row {i+1}: {row_text}")
                    
                    if len(rows) > 100:
                        text_lines.append(f"... and {len(rows) - 100} more rows")
                    
                    return "\n".join(text_lines)
                else:
                    return "Empty CSV file"
                    
        except Exception as e:
            raise IngestionError(f"CSV extraction failed: {str(e)}")
    
    async def ingest_directory(self, directory_path: Union[str, Path], 
                             recursive: bool = True) -> List[Dict]:
        """Ingest all supported files from a directory"""
        path = Path(directory_path)
        
        if not path.is_dir():
            raise IngestionError(f"Directory not found: {path}")
        
        items = []
        error_aggregator = ErrorAggregator("directory_ingest")
        
        # Find all supported files
        pattern = "**/*" if recursive else "*"
        for file_path in path.glob(pattern):
            if file_path.is_file() and file_path.suffix.lower() in self.SUPPORTED_EXTENSIONS:
                try:
                    item = self.ingest_file(file_path)
                    items.append(item)
                    error_aggregator.add_success()
                except Exception as e:
                    error_aggregator.add_error(e, {"file_path": str(file_path)})
        
        error_aggregator.report()
        return items

class WebScraper:
    """Scrapes content from web pages"""
    
    def __init__(self):
        self.session = None
    
    async def __aenter__(self):
        self.session = httpx.AsyncClient(
            timeout=30,
            headers={
                "User-Agent": "delPHI-Oracle/5.0 (Advanced Information Aggregator)"
            }
        )
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.aclose()
    
    @monitor_performance("web_scrape")
    async def scrape_page(self, url: str, extract_links: bool = False) -> Dict:
        """Scrape content from a web page"""
        try:
            response = await self.session.get(url)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, "html.parser")
            
            # Extract main content
            content = self._extract_main_content(soup)
            
            # Extract metadata
            title = soup.find("title")
            title_text = title.get_text().strip() if title else ""
            
            meta_description = soup.find("meta", attrs={"name": "description"})
            description = meta_description.get("content", "") if meta_description else ""
            
            # Extract links if requested
            links = []
            if extract_links:
                for link in soup.find_all("a", href=True):
                    href = link["href"]
                    if href.startswith("http"):
                        links.append({
                            "url": href,
                            "text": link.get_text().strip()
                        })
            
            item = {
                "id": hashlib.sha256(url.encode()).hexdigest(),
                "source": "web",
                "url": url,
                "title": title_text,
                "description": description,
                "content": content,
                "links": links,
                "scraped_at": datetime.utcnow().isoformat(),
                "tags": ["web", "scraped"]
            }
            
            logger.info("Web page scraped", 
                       url=url, 
                       content_length=len(content),
                       links_found=len(links))
            
            return item
            
        except Exception as e:
            logger.error("Web scraping failed", url=url, error=str(e))
            raise IngestionError(f"Failed to scrape {url}: {str(e)}")
    
    def _extract_main_content(self, soup: BeautifulSoup) -> str:
        """Extract main content from HTML, filtering out navigation and ads"""
        
        # Remove unwanted elements
        for element in soup(["script", "style", "nav", "header", "footer", "aside"]):
            element.decompose()
        
        # Try to find main content areas
        main_selectors = [
            "main",
            "article",
            ".content",
            ".main-content",
            "#content",
            "#main"
        ]
        
        for selector in main_selectors:
            main_element = soup.select_one(selector)
            if main_element:
                return main_element.get_text(separator=" ", strip=True)
        
        # Fallback to body content
        body = soup.find("body")
        if body:
            return body.get_text(separator=" ", strip=True)
        
        # Last resort - all text
        return soup.get_text(separator=" ", strip=True)

class SourceManager:
    """Coordinates ingestion from all sources"""
    
    def __init__(self):
        self.rss_watcher = RSSWatcher()
        self.file_ingester = FileIngester()
        self.web_scraper = WebScraper()
    
    async def ingest_from_nitter(self, query: Optional[str] = None, 
                               username: Optional[str] = None,
                               count: int = 20) -> List[Dict]:
        """Ingest data from Nitter"""
        try:
            if query:
                posts = await nitter_client.search(query, count=count)
            elif username:
                posts = await nitter_client.get_user_posts(username, count=count)
            else:
                raise IngestionError("Either query or username must be provided")
            
            # Normalize format
            normalized_posts = []
            for post in posts:
                normalized_post = {
                    "id": post.get("id", ""),
                    "source": "nitter",
                    "content": post.get("text", ""),
                    "author": post.get("user", {}).get("username", ""),
                    "timestamp": post.get("created_at", ""),
                    "url": post.get("url", ""),
                    "metrics": {
                        "likes": post.get("likes", 0),
                        "retweets": post.get("retweets", 0),
                        "replies": post.get("replies", 0)
                    },
                    "tags": ["social", "twitter"],
                    "raw": post
                }
                normalized_posts.append(normalized_post)
            
            logger.info("Nitter ingestion completed", 
                       query=query, 
                       username=username, 
                       post_count=len(normalized_posts))
            
            return normalized_posts
            
        except Exception as e:
            logger.error("Nitter ingestion failed", 
                        query=query, 
                        username=username, 
                        error=str(e))
            raise
    
    async def ingest_all_sources(self, 
                               nitter_queries: Optional[List[str]] = None,
                               rss_feeds: Optional[List[str]] = None,
                               file_paths: Optional[List[str]] = None,
                               web_urls: Optional[List[str]] = None) -> List[Dict]:
        """Ingest from all specified sources"""
        
        all_items = []
        error_aggregator = ErrorAggregator("multi_source_ingest")
        
        # Nitter ingestion
        if nitter_queries:
            for query in nitter_queries:
                try:
                    items = await self.ingest_from_nitter(query=query)
                    all_items.extend(items)
                    error_aggregator.add_success()
                except Exception as e:
                    error_aggregator.add_error(e, {"source": "nitter", "query": query})
        
        # RSS ingestion
        if rss_feeds:
            for feed_url in rss_feeds:
                self.rss_watcher.add_feed(feed_url)
            
            try:
                rss_items = await self.rss_watcher.check_all_feeds()
                all_items.extend(rss_items)
                error_aggregator.add_success()
            except Exception as e:
                error_aggregator.add_error(e, {"source": "rss"})
        
        # File ingestion
        if file_paths:
            for file_path in file_paths:
                try:
                    if Path(file_path).is_dir():
                        items = await self.file_ingester.ingest_directory(file_path)
                    else:
                        items = [self.file_ingester.ingest_file(file_path)]
                    all_items.extend(items)
                    error_aggregator.add_success()
                except Exception as e:
                    error_aggregator.add_error(e, {"source": "file", "path": file_path})
        
        # Web scraping
        if web_urls:
            async with WebScraper() as scraper:
                for url in web_urls:
                    try:
                        item = await scraper.scrape_page(url)
                        all_items.append(item)
                        error_aggregator.add_success()
                    except Exception as e:
                        error_aggregator.add_error(e, {"source": "web", "url": url})
        
        error_aggregator.report()
        
        logger.info("Multi-source ingestion completed", 
                   total_items=len(all_items),
                   nitter_queries=len(nitter_queries or []),
                   rss_feeds=len(rss_feeds or []),
                   file_paths=len(file_paths or []),
                   web_urls=len(web_urls or []))
        
        return all_items

# Global source manager instance
source_manager = SourceManager()
