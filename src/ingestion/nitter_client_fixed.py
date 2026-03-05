"""
delPHI Oracle - Fixed Nitter Client

Uses RSS feeds and HTML scraping (NOT fake API endpoints)
Provides robust Nitter access with failover, rate limiting, and session management
"""

import httpx
import asyncio
import random
import time
from typing import List, Dict, Optional, Any, Tuple
from urllib.parse import quote, urljoin
from datetime import datetime, timedelta
import json
import hashlib
from dataclasses import dataclass, field
import feedparser
from bs4 import BeautifulSoup

from ..core.config import config, get_nitter_instances
from ..core.logging import logger, monitor_performance, retry_with_backoff, DelPHIError, RateLimitError, IngestionError


@dataclass
class NitterInstance:
    """Represents a Nitter instance with health and performance metrics"""
    url: str
    latency: float = 0.0
    uptime: float = 1.0
    rate_limit_remaining: int = 60
    rate_limit_reset: datetime = field(default_factory=datetime.utcnow)
    last_error: Optional[str] = None
    consecutive_failures: int = 0
    trust_score: float = 1.0
    auth_token: Optional[str] = None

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

        failure_penalty = min(self.consecutive_failures * 0.1, 0.5)
        latency_penalty = min(self.latency / 10.0, 0.3)
        self.trust_score = max(0.1, self.uptime - failure_penalty - latency_penalty)

    def is_available(self) -> bool:
        """Check if instance is available for requests"""
        if self.consecutive_failures >= 5:
            return False
        if self.rate_limit_remaining <= 0 and datetime.utcnow() < self.rate_limit_reset:
            return False
        return True

    def get_headers(self) -> Dict[str, str]:
        """Get headers for requests"""
        return {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/rss+xml, application/xml, text/html;q=0.9, */*;q=0.8",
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

    async def get_best_instance(self) -> NitterInstance:
        """Get the best available instance based on trust score"""
        await self._health_check_if_needed()

        available_instances = [
            inst for inst in self.instances.values() 
            if inst.is_available()
        ]

        if not available_instances:
            available_instances = list(self.instances.values())
            if not available_instances:
                raise IngestionError("No Nitter instances available")

        available_instances.sort(key=lambda x: x.trust_score, reverse=True)
        return available_instances[0]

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

    async def _check_instance_health(self, instance: NitterInstance):
        """Check health of instance via RSS feed"""
        start_time = time.time()
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                # Use RSS feed for health check (not fake /api/v1/status)
                response = await client.get(
                    f"{instance.url}/twitter/rss",
                    headers=instance.get_headers()
                )
                latency = time.time() - start_time

                if response.status_code == 200 and 'rss' in response.text.lower():
                    instance.update_metrics(True, latency)
                else:
                    instance.update_metrics(False, latency, f"Status {response.status_code}")
        except Exception as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, str(e))


class AdvancedNitterClient:
    """
    Production Nitter client using RSS feeds and HTML scraping.
    
    NOTE: Nitter does NOT have a formal REST API. This client uses:
    1. RSS feeds for posts (/{username}/rss)
    2. HTML scraping for profiles and search
    3. Multiple instance failover
    """

    def __init__(self):
        self.instance_manager = NitterInstanceManager()
        self._session: Optional[httpx.AsyncClient] = None

    async def _get_session(self) -> httpx.AsyncClient:
        """Get or create HTTP session"""
        if self._session is None or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                follow_redirects=True,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                }
            )
        return self._session

    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def get_user_posts(
        self,
        username: str,
        count: int = 20
    ) -> List[Dict[str, Any]]:
        """
        Get user posts via RSS feed (NOT fake API).
        
        Args:
            username: Twitter username (without @)
            count: Number of posts to retrieve
            
        Returns:
            List of post dictionaries
        """
        instance = await self.instance_manager.get_best_instance()
        
        # Use RSS feed - this is the REAL Nitter endpoint
        url = f"{instance.url}/{username}/rss"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(
                url,
                headers=instance.get_headers()
            )
            
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)

            if response.status_code != 200:
                raise IngestionError(
                    f"Nitter returned status {response.status_code}",
                    {"username": username, "instance": instance.url}
                )

            # Parse RSS feed
            feed = feedparser.parse(response.text)
            
            posts = []
            for entry in feed.entries[:count]:
                post = self._parse_rss_entry(entry, username)
                if post:
                    posts.append(post)

            logger.info(
                "Retrieved user posts via RSS",
                username=username,
                count=len(posts),
                instance=instance.url
            )

            return posts

        except httpx.TimeoutException as e:
            instance.update_metrics(False, 30.0, "Timeout")
            raise RateLimitError(f"Nitter request timed out: {e}")
        except Exception as e:
            instance.update_metrics(False, 0.0, str(e))
            raise IngestionError(f"Failed to get user posts: {e}")

    def _parse_rss_entry(
        self,
        entry: feedparser.FeedParserDict,
        username: str
    ) -> Optional[Dict[str, Any]]:
        """Parse RSS feed entry into post dictionary"""
        try:
            # Extract post ID from URL
            post_url = entry.get('link', '')
            post_id = post_url.split('/status/')[-1] if '/status/' in post_url else None
            
            # Extract timestamp
            published = entry.get('published', '')
            if published:
                # Parse RSS date format
                timestamp = datetime.strptime(
                    published.split('+')[0].strip(),
                    '%a, %d %b %Y %H:%M:%S'
                )
            else:
                timestamp = datetime.utcnow()

            # Extract content
            content = entry.get('title', '')
            
            # Extract engagement metrics from content
            retweets = 0
            likes = 0
            
            # Parse engagement from RSS content
            if 'RTs' in content:
                try:
                    rt_match = re.search(r'(\d+) RTs?', content)
                    if rt_match:
                        retweets = int(rt_match.group(1))
                except:
                    pass
            
            if 'likes' in content.lower():
                try:
                    like_match = re.search(r'(\d+) likes?', content)
                    if like_match:
                        likes = int(like_match.group(1))
                except:
                    pass

            return {
                'id': post_id,
                'text': content,
                'author': username,
                'timestamp': timestamp.isoformat(),
                'url': post_url,
                'retweets': retweets,
                'likes': likes,
                'replies': 0,  # Not available in RSS
                'source': 'nitter_rss'
            }

        except Exception as e:
            logger.warning(f"Failed to parse RSS entry: {e}")
            return None

    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def get_user_profile(self, username: str) -> Dict[str, Any]:
        """
        Get user profile via HTML scraping (NOT fake API).
        
        Args:
            username: Twitter username
            
        Returns:
            Profile dictionary
        """
        instance = await self.instance_manager.get_best_instance()
        url = f"{instance.url}/{username}"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(
                url,
                headers=instance.get_headers()
            )
            
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)

            if response.status_code != 200:
                raise IngestionError(
                    f"Nitter returned status {response.status_code}",
                    {"username": username}
                )

            # Parse HTML for profile info
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract profile stats
            profile_stats = {}
            stats_div = soup.find('div', class_='profile-stats')
            if stats_div:
                for stat in stats_div.find_all('li'):
                    stat_class = stat.get('class', [])
                    if 'profile-statlist' in stat_class:
                        value = stat.find('a').get('title', '0')
                        try:
                            # Parse "1,234" format
                            value = value.replace(',', '')
                            profile_stats[stat_class[0]] = int(value) if value.isdigit() else 0
                        except:
                            profile_stats[stat_class[0]] = 0

            # Extract profile info
            profile_div = soup.find('div', class_='profile-card')
            fullname = ''
            bio = ''
            
            if profile_div:
                fullname_elem = profile_div.find('a', class_='profile-card-fullname')
                if fullname_elem:
                    fullname = fullname_elem.get('title', '')
                
                bio_elem = profile_div.find('div', class_='profile-bio')
                if bio_elem:
                    bio = bio_elem.get_text(strip=True)

            return {
                'username': username,
                'fullname': fullname,
                'bio': bio,
                'location': '',  # Not easily extractable
                'website': '',  # Not easily extractable
                'joined': '',  # Not easily extractable
                'following': profile_stats.get('following', 0),
                'followers': profile_stats.get('followers', 0),
                'tweets': profile_stats.get('tweets', 0),
                'likes': profile_stats.get('likes', 0),
                'media': profile_stats.get('media', 0),
                'source': 'nitter_html'
            }

        except httpx.TimeoutException as e:
            instance.update_metrics(False, 30.0, "Timeout")
            raise RateLimitError(f"Nitter request timed out: {e}")
        except Exception as e:
            instance.update_metrics(False, 0.0, str(e))
            raise IngestionError(f"Failed to get profile: {e}")

    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def search_posts(
        self,
        query: str,
        count: int = 20
    ) -> List[Dict[str, Any]]:
        """
        Search posts via HTML scraping (NOT fake API).
        
        Args:
            query: Search query
            count: Number of posts
            
        Returns:
            List of matching posts
        """
        instance = await self.instance_manager.get_best_instance()
        url = f"{instance.url}/search?q={quote(query)}&f=tweets"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(
                url,
                headers=instance.get_headers()
            )
            
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)

            if response.status_code != 200:
                raise IngestionError(f"Nitter returned status {response.status_code}")

            # Parse HTML for search results
            soup = BeautifulSoup(response.text, 'html.parser')
            
            posts = []
            for tweet_div in soup.find_all('div', class_='tweet', limit=count):
                post = self._parse_tweet_html(tweet_div)
                if post:
                    posts.append(post)

            return posts

        except Exception as e:
            instance.update_metrics(False, 0.0, str(e))
            raise IngestionError(f"Search failed: {e}")

    def _parse_tweet_html(
        self,
        tweet_div: BeautifulSoup
    ) -> Optional[Dict[str, Any]]:
        """Parse tweet HTML into dictionary"""
        try:
            # Extract tweet content
            content_div = tweet_div.find('div', class_='tweet-content')
            text = content_div.get_text(strip=True) if content_div else ''
            
            # Extract author
            author_link = tweet_div.find('a', class_='tweet-link')
            author = author_link.get('href', '').lstrip('/') if author_link else 'unknown'
            
            # Extract timestamp
            time_elem = tweet_div.find('span', class_='tweet-date')
            timestamp = datetime.utcnow()
            if time_elem and time_elem.find('a'):
                date_str = time_elem.find('a').get('title', '')
                try:
                    timestamp = datetime.strptime(date_str, '%H:%M · %b %d, %Y')
                except:
                    pass
            
            # Extract engagement
            stats = tweet_div.find('div', class_='tweet-stats')
            retweets = 0
            likes = 0
            if stats:
                all_stats = stats.find_all('strong')
                if len(all_stats) >= 2:
                    try:
                        retweets = int(all_stats[0].get_text().replace(',', ''))
                        likes = int(all_stats[1].get_text().replace(',', ''))
                    except:
                        pass

            return {
                'id': None,  # Not available in search HTML
                'text': text,
                'author': author,
                'timestamp': timestamp.isoformat(),
                'url': '',  # Not easily extractable
                'retweets': retweets,
                'likes': likes,
                'replies': 0,
                'source': 'nitter_search_html'
            }

        except Exception as e:
            logger.warning(f"Failed to parse tweet HTML: {e}")
            return None

    async def close(self):
        """Cleanup resources"""
        if self._session and not self._session.is_closed:
            await self._session.aclose()


# Singleton instance
_nitter_client: Optional[AdvancedNitterClient] = None


def get_nitter_client() -> AdvancedNitterClient:
    """Get or create Nitter client singleton"""
    global _nitter_client
    if _nitter_client is None:
        _nitter_client = AdvancedNitterClient()
    return _nitter_client
