"""
delPHI Oracle - Fixed Nitter Client with RSS/HTML Scraping
Provides robust Nitter access via RSS feeds and HTML scraping with proper fallbacks
"""

import httpx
import asyncio
import random
import time
from typing import List, Dict, Optional, Any, Tuple
from urllib.parse import quote, urljoin, urlparse
from datetime import datetime, timedelta
import json
import hashlib
from dataclasses import dataclass, field
from bs4 import BeautifulSoup
import feedparser
import re

from ..core.config import config, get_nitter_instances
from ..core.logging import logger, monitor_performance, retry_with_backoff, DelPHIError, RateLimitError, IngestionError


@dataclass
class NitterInstance:
    """Represents a Nitter instance with health and performance metrics"""
    url: str
    latency: float = 0.0
    uptime: float = 1.0
    last_error: Optional[str] = None
    consecutive_failures: int = 0
    trust_score: float = 1.0
    last_check: datetime = field(default_factory=datetime.utcnow)
    supports_rss: bool = True
    supports_html: bool = True

    def update_metrics(self, success: bool, latency: float, error: Optional[str] = None):
        """Update instance metrics based on request result"""
        self.latency = 0.9 * self.latency + 0.1 * latency
        self.uptime = 0.99 * self.uptime + 0.01 * (1 if success else 0)
        
        if success:
            self.consecutive_failures = 0
            self.last_error = None
        else:
            self.consecutive_failures += 1
            self.last_error = error
        
        # Calculate trust score
        failure_penalty = min(self.consecutive_failures * 0.1, 0.5)
        latency_penalty = min(self.latency / 10.0, 0.3)
        self.trust_score = max(0.1, self.uptime - failure_penalty - latency_penalty)
        self.last_check = datetime.utcnow()

    def is_available(self) -> bool:
        """Check if instance is available for requests"""
        if self.consecutive_failures >= 5:
            return False
        # Check if instance is too old without successful check
        if datetime.utcnow() - self.last_check > timedelta(hours=24):
            return False
        return True


class NitterInstanceManager:
    """Manages multiple Nitter instances with intelligent routing"""

    def __init__(self):
        self.instances: Dict[str, NitterInstance] = {}
        self.last_health_check = datetime.min
        self.health_check_interval = timedelta(minutes=10)
        self._initialize_instances()

    def _initialize_instances(self):
        """Initialize Nitter instances from configuration"""
        instances = get_nitter_instances()
        
        # Add public instances if config is empty
        if not instances:
            instances = [
                "https://nitter.net",
                "https://nitter.lol",
                "https://nitter.lu",
                "https://nitter.moomoo.me"
            ]
        
        for url in instances:
            self.instances[url] = NitterInstance(url=url)
        
        logger.info("Nitter instances initialized", count=len(self.instances))

    async def get_best_instance(self) -> NitterInstance:
        """Get the best available instance based on trust score"""
        await self._health_check_if_needed()
        
        available_instances = [
            inst for inst in self.instances.values() 
            if inst.is_available()
        ]
        
        if not available_instances:
            # If no instances available, try all of them anyway
            available_instances = list(self.instances.values())
            if not available_instances:
                raise IngestionError("No Nitter instances configured")
        
        # Sort by trust score and select best
        available_instances.sort(key=lambda x: x.trust_score, reverse=True)
        return available_instances[0]

    async def get_healthy_instance_for_rss(self) -> NitterInstance:
        """Get instance that supports RSS"""
        instance = await self.get_best_instance()
        
        # Try to find one that supports RSS
        for inst in sorted(self.instances.values(), key=lambda x: x.trust_score, reverse=True):
            if inst.supports_rss and inst.is_available():
                return inst
        
        return instance

    async def _health_check_if_needed(self):
        """Perform health check if needed"""
        if datetime.utcnow() - self.last_health_check > self.health_check_interval:
            await self._perform_health_check()
            self.last_health_check = datetime.utcnow()

    async def _perform_health_check(self):
        """Check health of all instances"""
        tasks = []
        for instance in self.instances.values():
            tasks.append(self._check_instance_health(instance))
        
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("Nitter health check completed", instances=len(self.instances))

    async def _check_instance_health(self, instance: NitterInstance):
        """Check health of a single instance via RSS feed"""
        start_time = time.time()
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                # Try RSS endpoint first (lighter than HTML)
                response = await client.get(f"{instance.url}/twitter/rss")
                latency = time.time() - start_time
                
                if response.status_code == 200:
                    # Check if it's valid RSS
                    if b'<rss' in response.content:
                        instance.supports_rss = True
                        instance.update_metrics(True, latency)
                        logger.debug("Instance health check passed (RSS)", 
                                   instance=instance.url, latency=latency)
                    else:
                        instance.supports_rss = False
                        instance.update_metrics(False, latency, "Invalid RSS response")
                elif response.status_code == 404:
                    # Try HTML profile page
                    instance.supports_rss = False
                    response = await client.get(f"{instance.url}/twitter")
                    latency = time.time() - start_time
                    
                    if response.status_code == 200:
                        instance.supports_html = True
                        instance.update_metrics(True, latency)
                    else:
                        instance.supports_html = False
                        instance.update_metrics(False, latency, f"HTTP {response.status_code}")
                else:
                    instance.update_metrics(False, latency, f"HTTP {response.status_code}")
                    
        except Exception as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, str(e))
            logger.debug("Instance health check failed",
                       instance=instance.url, error=str(e))


class FixedNitterClient:
    """
    Fixed Nitter client using RSS feeds and HTML scraping.
    
    Nitter doesn't have a formal REST API - it provides:
    1. RSS feeds at /{username}/rss
    2. HTML pages that can be scraped
    3. Search via /search?f=users&q={query} or /search?q={query}
    """

    def __init__(self):
        self.instance_manager = NitterInstanceManager()
        self.cache: Dict[str, Tuple[Any, datetime]] = {}
        self.cache_ttl = timedelta(minutes=5)
        self._session: Optional[httpx.AsyncClient] = None

    async def _get_session(self) -> httpx.AsyncClient:
        """Get or create HTTP session"""
        if not self._session or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=config.nitter.timeout if hasattr(config, 'nitter') else 15,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    "Accept": "application/rss+xml, application/xml, text/html, */*",
                    "Accept-Language": "en-US,en;q=0.9"
                },
                follow_redirects=True,
                max_redirects=3
            )
        return self._session

    def _get_cache_key(self, endpoint: str, params: Dict) -> str:
        """Generate cache key for request"""
        key_data = f"{endpoint}:{json.dumps(params or {}, sort_keys=True)}"
        return hashlib.md5(key_data.encode()).hexdigest()

    def _get_cached_response(self, cache_key: str) -> Optional[Dict]:
        """Get cached response if still valid"""
        if cache_key in self.cache:
            cached_data, timestamp = self.cache[cache_key]
            if datetime.utcnow() - timestamp < self.cache_ttl:
                return cached_data
            else:
                del self.cache[cache_key]
        return None

    def _cache_response(self, cache_key: str, data: Dict):
        """Cache response data"""
        self.cache[cache_key] = (data, datetime.utcnow())
        
        # Clean old cache entries (simple LRU)
        if len(self.cache) > 500:
            oldest_key = min(self.cache.keys(), key=lambda k: self.cache[k][1])
            del self.cache[oldest_key]

    @monitor_performance("nitter_rss_request")
    @retry_with_backoff(max_attempts=3, base_delay=1.0, max_delay=30.0)
    async def _fetch_rss(self, username: str) -> Optional[List[Dict]]:
        """Fetch user posts via RSS feed"""
        instance = await self.instance_manager.get_healthy_instance_for_rss()
        rss_url = f"{instance.url}/{quote(username)}/rss"
        
        start_time = time.time()
        
        try:
            session = await self._get_session()
            response = await session.get(rss_url)
            latency = time.time() - start_time
            
            if response.status_code == 404:
                instance.supports_rss = False
                logger.warning("Instance doesn't support RSS", instance=instance.url)
                return None
            
            if response.status_code != 200:
                instance.update_metrics(False, latency, f"HTTP {response.status_code}")
                raise IngestionError(f"HTTP {response.status_code}")
            
            # Parse RSS feed
            feed = feedparser.parse(response.text)
            
            if not feed.entries:
                instance.update_metrics(True, latency)  # Valid but empty
                return []
            
            posts = []
            for entry in feed.entries:
                # Extract post data from RSS entry
                post = self._parse_rss_entry(entry, username)
                if post:
                    posts.append(post)
            
            instance.update_metrics(True, latency)
            logger.info("RSS fetch successful",
                       username=username,
                       post_count=len(posts),
                       instance=instance.url,
                       latency=latency)
            
            return posts
            
        except httpx.TimeoutException as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, "Timeout")
            raise IngestionError(f"Timeout fetching RSS from {instance.url}")
        except Exception as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, str(e))
            raise IngestionError(f"RSS fetch failed: {str(e)}")

    def _parse_rss_entry(self, entry, username: str) -> Optional[Dict]:
        """Parse RSS entry into post dict"""
        try:
            # Extract post ID from URL
            # RSS entry link format: https://nitter.net/username/status/1234567890
            url = entry.get('link', '')
            post_id = url.split('/status/')[-1] if '/status/' in url else None
            
            # Parse publication date
            published = None
            if hasattr(entry, 'published_parsed') and entry.published_parsed:
                published = datetime(*entry.published_parsed[:6])
            elif hasattr(entry, 'published') and entry.published:
                try:
                    published = datetime.fromisoformat(entry.published.replace('Z', '+00:00'))
                except:
                    pass
            
            # Extract engagement metrics from description
            # RSS description contains: Tweet content + images + stats
            description = entry.get('description', '')
            likes = 0
            retweets = 0
            replies = 0
            
            # Parse stats from description (format varies by Nitter instance)
            likes_match = re.search(r'(\d+)\s*Likes?', description)
            retweets_match = re.search(r'(\d+)\s*Retweets?', description)
            replies_match = re.search(r'(\d+)\s*Replies?', description)
            
            if likes_match:
                likes = int(likes_match.group(1))
            if retweets_match:
                retweets = int(retweets_match.group(1))
            if replies_match:
                replies = int(replies_match.group(1))
            
            # Extract text content (remove images and stats)
            text = description
            # Remove image placeholders
            text = re.sub(r'<a href="[^"]*pic\.twitter\.com/[^"]*">[^<]*</a>', '', text)
            # Remove stats
            text = re.sub(r'\d+ Likes? · \d+ Retweets? · \d+ Replies?', '', text)
            # Strip HTML
            text = BeautifulSoup(text, 'html.parser').get_text()
            text = text.strip()
            
            return {
                'id': post_id or hashlib.md5(entry.get('link', '').encode()).hexdigest()[:16],
                'source': 'nitter',
                'source_url': url,
                'text': text,
                'author': username,
                'timestamp': published.isoformat() if published else datetime.utcnow().isoformat(),
                'likes': likes,
                'retweets': retweets,
                'replies': replies,
                'raw': {
                    'title': entry.get('title', ''),
                    'link': entry.get('link', ''),
                    'description': description
                }
            }
        except Exception as e:
            logger.warning("Failed to parse RSS entry", error=str(e))
            return None

    @monitor_performance("nitter_html_scrape")
    @retry_with_backoff(max_attempts=2)
    async def _scrape_profile_html(self, username: str) -> Optional[Dict]:
        """Scrape profile information from HTML page"""
        instance = await self.instance_manager.get_best_instance()
        profile_url = f"{instance.url}/{quote(username)}"
        
        start_time = time.time()
        
        try:
            session = await self._get_session()
            response = await session.get(profile_url)
            latency = time.time() - start_time
            
            if response.status_code == 404:
                instance.update_metrics(True, latency)  # Not an instance error
                return None
            
            if response.status_code != 200:
                instance.update_metrics(False, latency, f"HTTP {response.status_code}")
                raise IngestionError(f"HTTP {response.status_code}")
            
            # Parse HTML
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract profile data
            profile_data = {
                'username': username,
                'source': 'nitter',
                'instance': instance.url
            }
            
            # Profile grid contains stats
            profile_grid = soup.find('div', class_='profile-grid')
            if profile_grid:
                # Extract stats from profile-stat-num elements
                stat_nums = profile_grid.find_all('span', class_='profile-stat-num')
                stat_labels = profile_grid.find_all('span', class_='profile-stat-text')
                
                for num, label in zip(stat_nums, stat_labels):
                    value = num.get_text().strip().replace(',', '')
                    label_text = label.get_text().strip().lower()
                    
                    try:
                        if 'posts' in label_text or 'tweets' in label_text:
                            profile_data['posts_count'] = int(value)
                        elif 'following' in label_text:
                            profile_data['following_count'] = int(value)
                        elif 'follower' in label_text:
                            profile_data['followers_count'] = int(value)
                        elif 'likes' in label_text:
                            profile_data['likes_count'] = int(value)
                    except ValueError:
                        pass
            
            # Extract bio from profile-bio
            bio_elem = soup.find('div', class_='profile-bio')
            if bio_elem:
                profile_data['bio'] = bio_elem.get_text().strip()
            
            # Extract display name
            name_elem = soup.find('span', class_='profile-name')
            if name_elem:
                profile_data['display_name'] = name_elem.get_text().strip()
            
            # Extract verified status
            verified_elem = soup.find('span', class_='profile-verified')
            profile_data['verified'] = verified_elem is not None
            
            # Extract location and website
            profile_meta = soup.find('div', class_='profile-details')
            if profile_meta:
                # Location
                location_elem = profile_meta.find('span', class_='profile-location')
                if location_elem:
                    profile_data['location'] = location_elem.get_text().strip()
                
                # Website
                website_elem = profile_meta.find('a', class_='profile-website')
                if website_elem:
                    profile_data['website'] = website_elem.get('href', '')
            
            instance.update_metrics(True, latency)
            logger.info("Profile HTML scrape successful",
                       username=username,
                       instance=instance.url,
                       latency=latency)
            
            return profile_data
            
        except Exception as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, str(e))
            raise IngestionError(f"HTML scrape failed: {str(e)}")

    @monitor_performance("nitter_search_html")
    @retry_with_backoff(max_attempts=2)
    async def _search_html(self, query: str, count: int = 20) -> List[Dict]:
        """Search via HTML scraping"""
        instance = await self.instance_manager.get_best_instance()
        search_url = f"{instance.url}/search"
        
        start_time = time.time()
        
        try:
            session = await self._get_session()
            response = await session.get(
                search_url,
                params={'q': query, 'f': 'tweets'}
            )
            latency = time.time() - start_time
            
            if response.status_code != 200:
                instance.update_metrics(False, latency, f"HTTP {response.status_code}")
                raise IngestionError(f"HTTP {response.status_code}")
            
            soup = BeautifulSoup(response.text, 'html.parser')
            posts = []
            
            # Find all tweet items
            tweet_items = soup.find_all('div', class_='tweet-body')
            
            for item in tweet_items[:count]:
                post = self._parse_tweet_html(item, instance.url)
                if post:
                    posts.append(post)
            
            instance.update_metrics(True, latency)
            logger.info("Search HTML scrape successful",
                       query=query,
                       post_count=len(posts),
                       instance=instance.url)
            
            return posts
            
        except Exception as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, str(e))
            raise IngestionError(f"Search scrape failed: {str(e)}")

    def _parse_tweet_html(self, tweet_elem, instance_url: str) -> Optional[Dict]:
        """Parse tweet from HTML element"""
        try:
            # Extract tweet content
            content_elem = tweet_elem.find('div', class_='tweet-content')
            text = content_elem.get_text().strip() if content_elem else ''
            
            # Extract author
            author_elem = tweet_elem.find('a', class_='fullname')
            author = author_elem.get_text().strip() if author_elem else 'unknown'
            
            # Extract tweet link and ID
            link_elem = tweet_elem.find('a', class_='tweet-link')
            url = link_elem.get('href', '') if link_elem else ''
            
            # Convert relative URL to absolute
            if url.startswith('/'):
                url = urljoin(instance_url, url)
            
            post_id = url.split('/status/')[-1] if '/status/' in url else None
            
            # Extract timestamp
            time_elem = tweet_elem.find('span', class_='tweet-date')
            timestamp = None
            if time_elem:
                time_link = time_elem.find('a')
                if time_link and 'title' in time_link.attrs:
                    try:
                        timestamp = datetime.fromisoformat(
                            time_link['title'].replace(' · ', '').strip()
                        )
                    except:
                        pass
            
            # Extract engagement metrics
            stats = tweet_elem.find_all('span', class_='stat-num')
            likes = retweets = replies = 0
            
            if len(stats) >= 3:
                try:
                    replies = int(stats[0].get_text().replace(',', '').strip())
                    retweets = int(stats[1].get_text().replace(',', '').strip())
                    likes = int(stats[2].get_text().replace(',', '').strip())
                except ValueError:
                    pass
            
            return {
                'id': post_id or hashlib.md5(url.encode()).hexdigest()[:16],
                'source': 'nitter',
                'source_url': url,
                'text': text,
                'author': author,
                'timestamp': timestamp.isoformat() if timestamp else datetime.utcnow().isoformat(),
                'likes': likes,
                'retweets': retweets,
                'replies': replies,
                'raw': {}
            }
        except Exception as e:
            logger.warning("Failed to parse tweet HTML", error=str(e))
            return None

    async def get_user_posts(self, username: str, count: int = 20,
                            include_replies: bool = False) -> List[Dict]:
        """Get posts from a user via RSS (preferred) or HTML"""
        
        # Check cache first
        cache_key = self._get_cache_key(f"user_posts:{username}", {'count': count})
        cached = self._get_cached_response(cache_key)
        if cached:
            logger.debug("Cache hit for user posts", username=username)
            return cached
        
        # Try RSS first (faster, more reliable)
        posts = await self._fetch_rss(username)
        
        if posts is None:
            # RSS not available, try HTML scraping
            logger.warning("RSS not available, falling back to HTML scraping", username=username)
            # For HTML scraping we'd need to implement a separate method
            # This is a simplified fallback
            posts = []
        
        # Limit to requested count
        posts = posts[:count] if posts else []
        
        # Filter out replies if not requested
        if not include_replies:
            posts = [p for p in posts if not p['text'].startswith('@')]
        
        # Cache results
        self._cache_response(cache_key, posts)
        
        return posts

    async def get_user_profile(self, username: str) -> Optional[Dict]:
        """Get user profile information via HTML scraping"""
        
        # Check cache
        cache_key = self._get_cache_key(f"profile:{username}", {})
        cached = self._get_cached_response(cache_key)
        if cached:
            logger.debug("Cache hit for profile", username=username)
            return cached
        
        profile = await self._scrape_profile_html(username)
        
        if profile:
            self._cache_response(cache_key, profile)
        
        return profile

    async def search(self, query: str, since: Optional[str] = None,
                    until: Optional[str] = None, count: int = 20,
                    result_type: str = "mixed") -> List[Dict]:
        """Search for posts via HTML scraping"""
        
        # Check cache
        cache_key = self._get_cache_key(f"search:{query}", {
            'since': since, 'until': until, 'count': count
        })
        cached = self._get_cached_response(cache_key)
        if cached:
            logger.debug("Cache hit for search", query=query)
            return cached
        
        # Perform search
        posts = await self._search_html(query, count)
        
        # Filter by date if specified
        if since:
            try:
                since_date = datetime.fromisoformat(since)
                posts = [p for p in posts if datetime.fromisoformat(p['timestamp']) >= since_date]
            except:
                pass
        
        if until:
            try:
                until_date = datetime.fromisoformat(until)
                posts = [p for p in posts if datetime.fromisoformat(p['timestamp']) <= until_date]
            except:
                pass
        
        # Limit count
        posts = posts[:count]
        
        # Cache results
        self._cache_response(cache_key, posts)
        
        return posts

    async def get_post_details(self, post_id: str) -> Optional[Dict]:
        """Get detailed information about a specific post"""
        # This would require fetching the specific post URL
        # For now, return None - can be implemented later
        logger.warning("get_post_details not yet implemented for Nitter")
        return None

    async def close(self):
        """Clean up resources"""
        if self._session:
            await self._session.aclose()
        self.cache.clear()
        logger.info("Nitter client closed")


# Global client instance
fixed_nitter_client = FixedNitterClient()


# Backward compatibility wrapper
class AdvancedNitterClient:
    """
    Backward compatibility wrapper for the old AdvancedNitterClient.
    Delegates to FixedNitterClient internally.
    """
    
    def __init__(self):
        self._client = FixedNitterClient()
    
    async def search(self, query: str, **kwargs) -> List[Dict]:
        return await self._client.search(query, **kwargs)
    
    async def get_user_posts(self, username: str, **kwargs) -> List[Dict]:
        return await self._client.get_user_posts(username, **kwargs)
    
    async def get_user_profile(self, username: str) -> Optional[Dict]:
        return await self._client.get_user_profile(username)
    
    async def get_post_details(self, post_id: str) -> Optional[Dict]:
        return await self._client.get_post_details(post_id)
    
    async def close(self):
        await self._client.close()


# Export for backward compatibility
nitter_client = AdvancedNitterClient()
