"""
delPHI Oracle - Fixed Nitter Client
Provides robust Nitter access via RSS feeds and HTML scraping

NOTE: Nitter does NOT have a formal REST API. This client uses:
1. RSS feeds for timeline data (primary method)
2. HTML scraping for profile data and search (fallback)
3. Multiple instance failover for reliability
"""

import httpx
import asyncio
import time
from typing import List, Dict, Optional, Any
from urllib.parse import quote
from datetime import datetime, timedelta
import hashlib
from dataclasses import dataclass, field
from bs4 import BeautifulSoup
import feedparser
import re

from ..core.config import config, get_nitter_instances
from ..core.logging import logger, monitor_performance, retry_with_backoff, IngestionError
from ..core.production_utils import prod, retry_on_failure


@dataclass
class NitterInstance:
    """Represents a Nitter instance with health metrics"""
    url: str
    latency: float = 0.0
    uptime: float = 1.0
    last_error: Optional[str] = None
    consecutive_failures: int = 0
    trust_score: float = 1.0
    last_health_check: datetime = field(default_factory=datetime.min)
    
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
    
    def is_available(self) -> bool:
        """Check if instance is available for requests"""
        return self.consecutive_failures < 5
    
    def get_headers(self) -> Dict[str, str]:
        """Get headers for requests"""
        return {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }


class NitterInstanceManager:
    """Manages multiple Nitter instances with intelligent routing"""
    
    def __init__(self):
        self.instances: Dict[str, NitterInstance] = {}
        self.last_health_check = datetime.min
        self.health_check_interval = timedelta(minutes=5)
        self._initialize_instances()
    
    def _initialize_instances(self):
        """Initialize Nitter instances from configuration"""
        for url in get_nitter_instances():
            self.instances[url] = NitterInstance(url=url)
        logger.info("Nitter instances initialized", count=len(self.instances))
    
    async def get_best_instance(self) -> NitterInstance:
        """Get the best available instance based on trust score"""
        await self._health_check_if_needed()
        
        available = [inst for inst in self.instances.values() if inst.is_available()]
        
        if not available:
            # If no instances available, try the least bad one
            available = list(self.instances.values())
            if not available:
                raise IngestionError("No Nitter instances available")
        
        # Sort by trust score and select best
        available.sort(key=lambda x: x.trust_score, reverse=True)
        return available[0]
    
    async def _health_check_if_needed(self):
        """Perform health check if needed"""
        if datetime.utcnow() - self.last_health_check > self.health_check_interval:
            await self._perform_health_check()
            self.last_health_check = datetime.utcnow()
    
    async def _perform_health_check(self):
        """Check health of all instances concurrently"""
        tasks = [self._check_instance_health(inst) for inst in self.instances.values()]
        await asyncio.gather(*tasks, return_exceptions=True)
    
    async def _check_instance_health(self, instance: NitterInstance):
        """Check health of a single instance"""
        start_time = time.time()
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                # Test with a simple request to the instance root
                response = await client.get(
                    f"{instance.url}/",
                    headers=instance.get_headers(),
                    follow_redirects=True
                )
                latency = time.time() - start_time
                
                if response.status_code == 200:
                    instance.update_metrics(True, latency)
                    logger.debug("Instance health check passed", 
                               instance=instance.url, 
                               latency=f"{latency:.2f}s")
                else:
                    instance.update_metrics(False, latency, f"HTTP {response.status_code}")
                    
        except Exception as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, str(e))
            logger.debug("Instance health check failed", 
                       instance=instance.url, 
                       error=str(e))


class FixedNitterClient:
    """
    Fixed Nitter client using RSS feeds and HTML scraping.
    
    Methods:
    - RSS feeds for user timelines (most reliable)
    - HTML scraping for profiles and search
    - Multiple instance failover
    - Response caching
    """
    
    def __init__(self):
        self.instance_manager = NitterInstanceManager()
        self.cache: Dict[str, tuple] = {}  # key -> (data, timestamp)
        self.cache_ttl = timedelta(minutes=5)
        self._session: Optional[httpx.AsyncClient] = None
    
    async def get_session(self) -> httpx.AsyncClient:
        """Get or create HTTP session with connection pooling"""
        if not self._session or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=30.0,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                },
                follow_redirects=True,
                limits=httpx.Limits(max_connections=100, max_keepalive_connections=20)
            )
        return self._session
    
    def _get_cache_key(self, endpoint: str, params: Dict) -> str:
        """Generate cache key for request"""
        key_data = f"{endpoint}:{sorted(params.items())}"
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
        if len(self.cache) > 1000:
            oldest_key = min(self.cache.keys(), key=lambda k: self.cache[k][1])
            del self.cache[oldest_key]
    
    @monitor_performance("nitter_request")
    @retry_on_failure(max_retries=3, delay=1.0)
    async def _make_request(self, url: str, params: Optional[Dict] = None) -> str:
        """Make HTTP request with failover"""
        instance = await self.instance_manager.get_best_instance()
        full_url = f"{instance.url}{url}"
        
        start_time = time.time()
        
        try:
            session = await self.get_session()
            response = await session.get(
                full_url,
                params=params,
                headers=instance.get_headers()
            )
            
            latency = time.time() - start_time
            
            if response.status_code == 404:
                instance.update_metrics(True, latency)  # Not an instance error
                raise IngestionError(f"Resource not found: {full_url}")
            
            if response.status_code != 200:
                error_msg = f"HTTP {response.status_code}"
                instance.update_metrics(False, latency, error_msg)
                raise IngestionError(error_msg)
            
            # Success
            instance.update_metrics(True, latency)
            return response.text
            
        except httpx.TimeoutException as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, "Timeout")
            raise IngestionError(f"Request timeout to {instance.url}")
        except httpx.ConnectError as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, "Connection error")
            raise IngestionError(f"Connection error to {instance.url}")
    
    def _parse_rss_item(self, item: Any, username: str) -> Dict[str, Any]:
        """Parse RSS feed item into standard post format"""
        # Extract post ID from link
        link = item.get('link', '')
        post_id = link.split('/status/')[-1] if '/status/' in link else ''
        
        # Parse publication date
        published = None
        if hasattr(item, 'published_parsed') and item.published_parsed:
            try:
                published = datetime(*item.published_parsed[:6])
            except:
                published = datetime.utcnow()
        
        # Extract engagement metrics from content
        content = item.get('content', [{}])[0].get('value', '') if item.get('content') else ''
        
        # Parse engagement from RSS content (format varies by instance)
        likes = 0
        retweets = 0
        replies = 0
        
        # Try to extract numbers from content
        like_match = re.search(r'(\d+)\s*Likes?', content)
        retweet_match = re.search(r'(\d+)\s*Retweets?', content)
        reply_match = re.search(r'(\d+)\s*Replies?', content)
        
        if like_match:
            likes = int(like_match.group(1))
        if retweet_match:
            retweets = int(retweet_match.group(1))
        if reply_match:
            replies = int(reply_match.group(1))
        
        return {
            'id': post_id,
            'source': 'nitter',
            'source_url': link,
            'text': item.get('title', ''),
            'content': item.get('title', ''),  # RSS title contains the tweet text
            'author': username,
            'timestamp': published.isoformat() if published else datetime.utcnow().isoformat(),
            'created_at': published,
            'likes': likes,
            'retweets': retweets,
            'replies': replies,
            'raw': dict(item)
        }
    
    @monitor_performance("nitter_get_user_posts")
    async def get_user_posts(self, username: str, count: int = 20) -> List[Dict[str, Any]]:
        """
        Get posts from a user via RSS feed.
        
        This is the MOST RELIABLE method for getting Twitter data from Nitter.
        RSS endpoint: /{username}/rss
        
        Args:
            username: Twitter username (without @)
            count: Number of posts to retrieve (max 40 per RSS feed)
        
        Returns:
            List of post dictionaries
        """
        # Check cache first
        cache_key = self._get_cache_key(f"/{username}/rss", {'count': count})
        cached = self._get_cached_response(cache_key)
        if cached:
            logger.debug("Cache hit for user posts", username=username)
            return cached
        
        try:
            # Fetch RSS feed - THIS IS THE CORRECT ENDPOINT
            html_content = await self._make_request(f"/{username}/rss")
            
            # Parse RSS feed
            feed = feedparser.parse(html_content)
            
            if not feed.entries:
                logger.warning("No posts found in RSS feed", username=username)
                return []
            
            # Parse entries
            posts = []
            for item in feed.entries[:min(count, 40)]:  # RSS limit
                post = self._parse_rss_item(item, username)
                posts.append(post)
            
            # Cache results
            self._cache_response(cache_key, posts)
            
            logger.info("User posts retrieved via RSS",
                       username=username,
                       post_count=len(posts))
            
            return posts
            
        except Exception as e:
            logger.error("Failed to get user posts", username=username, error=str(e))
            raise IngestionError(f"Failed to get posts for @{username}: {str(e)}")
    
    def _parse_profile_html(self, html: str, username: str) -> Dict[str, Any]:
        """Parse profile HTML page"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Extract profile info from HTML
        profile_data = {
            'username': username,
            'source': 'nitter',
            'display_name': username,
            'bio': '',
            'followers_count': 0,
            'following_count': 0,
            'posts_count': 0,
            'verified': False,
            'location': None,
            'website': None,
            'joined_date': None,
            'avatar_url': None,
            'banner_url': None
        }
        
        # Try to find profile stats
        profile_stats = soup.find_all('div', class_='profile-statlist')
        if profile_stats:
            for stat in profile_stats[0].find_all('li'):
                stat_value = stat.find('span', class_='profile-stat-value')
                stat_label = stat.find('span', class_='profile-stat-label')
                
                if stat_value and stat_label:
                    value_text = stat_value.get_text(strip=True)
                    label_text = stat_label.get_text(strip=True).lower()
                    
                    try:
                        # Parse numbers (may contain K, M suffixes)
                        value = prod.safe_parse_number(value_text.replace(',', ''))
                        
                        if 'tweets' in label_text or 'posts' in label_text:
                            profile_data['posts_count'] = value
                        elif 'followers' in label_text:
                            profile_data['followers_count'] = value
                        elif 'following' in label_text or 'follows' in label_text:
                            profile_data['following_count'] = value
                    except:
                        pass
        
        # Try to find bio/description
        profile_bio = soup.find('div', class_='profile-bio')
        if profile_bio:
            profile_data['bio'] = profile_bio.get_text(strip=True)
        
        # Try to find display name
        profile_name = soup.find('span', class_='profile-name')
        if profile_name:
            profile_data['display_name'] = profile_name.get_text(strip=True)
        
        # Try to find join date
        profile_join = soup.find('span', class_='profile-join-date')
        if profile_join:
            profile_data['joined_date'] = profile_join.get_text(strip=True)
        
        # Try to find avatar
        avatar_img = soup.find('img', class_='profile-card-avatar')
        if avatar_img and avatar_img.get('src'):
            profile_data['avatar_url'] = avatar_img['src']
        
        return profile_data
    
    @monitor_performance("nitter_get_profile")
    async def get_user_profile(self, username: str) -> Optional[Dict[str, Any]]:
        """
        Get user profile via HTML scraping.
        
        Args:
            username: Twitter username (without @)
        
        Returns:
            Profile dictionary or None if not found
        """
        # Check cache
        cache_key = self._get_cache_key(f"/{username}", {})
        cached = self._get_cached_response(cache_key)
        if cached:
            logger.debug("Cache hit for profile", username=username)
            return cached
        
        try:
            html_content = await self._make_request(f"/{username}")
            profile = self._parse_profile_html(html_content, username)
            
            if profile['posts_count'] == 0 and profile['followers_count'] == 0:
                # Likely a failed parse or private account
                logger.warning("Profile data appears empty", username=username)
                return None
            
            # Cache results
            self._cache_response(cache_key, profile)
            
            logger.info("Profile retrieved",
                       username=username,
                       followers=profile['followers_count'])
            
            return profile
            
        except IngestionError as e:
            if "404" in str(e):
                logger.warning("Profile not found", username=username)
                return None
            raise
        except Exception as e:
            logger.error("Failed to get profile", username=username, error=str(e))
            raise IngestionError(f"Failed to get profile for @{username}: {str(e)}")
    
    def _parse_search_html(self, html: str, query: str) -> List[Dict[str, Any]]:
        """Parse search results HTML page"""
        soup = BeautifulSoup(html, 'html.parser')
        posts = []
        
        # Find all tweet items
        tweet_items = soup.find_all('div', class_='tweet-body')
        
        for tweet in tweet_items:
            try:
                # Extract tweet text
                text_elem = tweet.find('div', class_='tweet-content')
                text = text_elem.get_text(strip=True) if text_elem else ''
                
                # Extract author
                author_elem = tweet.find('a', class_='fullname')
                author = author_elem.get_text(strip=True) if author_elem else 'unknown'
                
                # Extract link and ID
                link_elem = tweet.find('a', href=lambda x: x and '/status/' in x)
                link = link_elem.get('href', '') if link_elem else ''
                post_id = link.split('/status/')[-1] if '/status/' in link else ''
                
                # Extract timestamp
                time_elem = tweet.find('span', class_='tweet-date')
                timestamp = None
                if time_elem:
                    time_link = time_elem.find('a')
                    if time_link and time_link.get('title'):
                        try:
                            timestamp = datetime.fromisoformat(
                                time_link['title'].replace(' · ', 'T')
                            )
                        except:
                            timestamp = datetime.utcnow()
                
                # Extract engagement
                def get_stat(stat_class: str) -> int:
                    stat_elem = tweet.find('span', class_=stat_class)
                    if stat_elem:
                        try:
                            return prod.safe_parse_number(
                                stat_elem.get_text(strip=True).replace(',', '')
                            ) or 0
                        except:
                            pass
                    return 0
                
                posts.append({
                    'id': post_id,
                    'source': 'nitter',
                    'source_url': f"https://nitter.net{link}" if link else '',
                    'text': text,
                    'content': text,
                    'author': author,
                    'timestamp': timestamp.isoformat() if timestamp else datetime.utcnow().isoformat(),
                    'created_at': timestamp,
                    'likes': get_stat('tweet-stat-stat'),
                    'retweets': 0,  # Hard to extract reliably from HTML
                    'replies': 0,
                    'raw': str(tweet)
                })
                
            except Exception as e:
                logger.debug("Failed to parse tweet", error=str(e))
                continue
        
        return posts
    
    @monitor_performance("nitter_search")
    async def search(self, query: str, count: int = 20, 
                    since: Optional[str] = None,
                    until: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Search for posts via HTML scraping.
        
        Note: Search is less reliable than RSS feeds and may not work on all instances.
        
        Args:
            query: Search query
            count: Number of results
            since: Start date (ISO format)
            until: End date (ISO format)
        
        Returns:
            List of matching posts
        """
        # Check cache
        cache_key = self._get_cache_key("/search", {'q': query, 'count': count})
        cached = self._get_cached_response(cache_key)
        if cached:
            logger.debug("Cache hit for search", query=query)
            return cached
        
        try:
            # Build search URL
            params = {'q': query, 'f=tweets'}
            
            if since:
                params['since'] = since
            if until:
                params['until'] = until
            
            html_content = await self._make_request("/search", params)
            posts = self._parse_search_html(html_content, query)
            
            # Limit results
            posts = posts[:count]
            
            # Cache results
            self._cache_response(cache_key, posts)
            
            logger.info("Search completed",
                       query=query,
                       result_count=len(posts))
            
            return posts
            
        except Exception as e:
            logger.error("Search failed", query=query, error=str(e))
            raise IngestionError(f"Search failed for '{query}': {str(e)}")
    
    async def get_post(self, post_id: str) -> Optional[Dict[str, Any]]:
        """
        Get a specific post by ID.
        
        Args:
            post_id: Twitter post ID
        
        Returns:
            Post dictionary or None if not found
        """
        try:
            # Construct URL for specific post
            html_content = await self._make_request(f"/i/status/{post_id}")
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # Find the tweet body
            tweet_body = soup.find('div', class_='tweet-body')
            if not tweet_body:
                return None
            
            # Parse similar to search results
            posts = self._parse_search_html(html_content, '')
            return posts[0] if posts else None
            
        except Exception as e:
            logger.error("Failed to get post", post_id=post_id, error=str(e))
            return None
    
    async def close(self):
        """Clean up resources"""
        if self._session and not self._session.is_closed:
            await self._session.aclose()
        
        # Clear cache
        self.cache.clear()
        logger.info("Nitter client closed")


# Global client instance
fixed_nitter_client = FixedNitterClient()


# Convenience functions
async def get_nitter_posts(username: str, count: int = 20) -> List[Dict]:
    """Get posts from a Twitter user via Nitter"""
    return await fixed_nitter_client.get_user_posts(username, count)


async def get_nitter_profile(username: str) -> Optional[Dict]:
    """Get profile info for a Twitter user via Nitter"""
    return await fixed_nitter_client.get_user_profile(username)


async def search_nitter(query: str, count: int = 20) -> List[Dict]:
    """Search for posts via Nitter"""
    return await fixed_nitter_client.search(query, count)


# Initialize on module load
logger.info("Fixed Nitter client module loaded (RSS + HTML scraping)")
