"""
delPHI Oracle - Alternative Frontend Client

Privacy-focused alternative frontends for major platforms:
- Reddit → Libreddit, Teddit
- YouTube → Piped, Invidious
- TikTok → ProxiTok
- Medium → Scribe
- Wikipedia → Wikiless
- Google Search → Whoogle
- Translate → Lingva
- Imgur → Rimgu
- Flickr → Photoview
- Instagram → Proxitok (limited)
- Mastodon → various frontends
- Bluesky → various clients

All frontends are:
- Open source
- Privacy-focused (no tracking)
- Self-hostable
- API-compatible
- Free to use
"""

import httpx
import asyncio
import time
from typing import List, Dict, Optional, Any, Tuple
from urllib.parse import quote, urljoin
from datetime import datetime, timedelta
from dataclasses import dataclass, field
import feedparser
from bs4 import BeautifulSoup
import json

from ..core.config import config
from ..core.logging import logger, monitor_performance, retry_with_backoff, IngestionError


# ============================================================================
# Instance Configuration
# ============================================================================

@dataclass
class AlternativeInstance:
    """Represents an alternative frontend instance"""
    name: str
    base_url: str
    platform: str
    latency: float = 0.0
    uptime: float = 1.0
    last_error: Optional[str] = None
    consecutive_failures: int = 0
    trust_score: float = 1.0
    last_checked: datetime = field(default_factory=datetime.utcnow)
    
    def update_metrics(self, success: bool, latency: float, error: Optional[str] = None):
        """Update instance metrics"""
        self.latency = 0.9 * self.latency + 0.1 * latency
        self.uptime = 0.99 * self.uptime + 0.01 * (1 if success else 0)
        
        if success:
            self.consecutive_failures = 0
            self.last_error = None
        else:
            self.consecutive_failures += 1
            self.last_error = error
        
        self.last_checked = datetime.utcnow()
        
        # Calculate trust score
        failure_penalty = min(self.consecutive_failures * 0.1, 0.5)
        latency_penalty = min(self.latency / 10.0, 0.3)
        self.trust_score = max(0.1, self.uptime - failure_penalty - latency_penalty)
    
    def is_available(self) -> bool:
        """Check if instance is available"""
        if self.consecutive_failures >= 5:
            return False
        return self.trust_score > 0.3


# ============================================================================
# Instance Managers
# ============================================================================

class InstanceManager:
    """Manages multiple instances with intelligent routing"""
    
    def __init__(self, platform: str, instances: List[AlternativeInstance]):
        self.platform = platform
        self.instances = {inst.base_url: inst for inst in instances}
        self.last_health_check = datetime.min
        self.health_check_interval = timedelta(minutes=10)
    
    async def get_best_instance(self) -> AlternativeInstance:
        """Get best available instance"""
        await self._health_check_if_needed()
        
        available = [
            inst for inst in self.instances.values() 
            if inst.is_available()
        ]
        
        if not available:
            available = list(self.instances.values())
        
        if not available:
            raise IngestionError(f"No instances available for {self.platform}")
        
        available.sort(key=lambda x: x.trust_score, reverse=True)
        return available[0]
    
    async def _health_check_if_needed(self):
        """Perform health check if needed"""
        if datetime.utcnow() - self.last_health_check > self.health_check_interval:
            await self._perform_health_check()
            self.last_health_check = datetime.utcnow()
    
    async def _perform_health_check(self):
        """Check health of all instances"""
        tasks = [self._check_instance(inst) for inst in self.instances.values()]
        await asyncio.gather(*tasks, return_exceptions=True)
    
    async def _check_instance(self, instance: AlternativeInstance):
        """Check instance health"""
        start_time = time.time()
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(instance.base_url)
                latency = time.time() - start_time
                instance.update_metrics(response.status_code == 200, latency)
        except Exception as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, str(e))


# ============================================================================
# Pre-configured Instances
# ============================================================================

LIBREDDIT_INSTANCES = [
    AlternativeInstance("libreddit", "https://libreddit.privacy.com.hk", "reddit"),
    AlternativeInstance("libreddit-in", "https://libreddit.kavin.rocks", "reddit"),
    AlternativeInstance("teddit", "https://teddit.net", "reddit"),
    AlternativeInstance("teddit-io", "https://teddit.io", "reddit"),
]

PIPED_INSTANCES = [
    AlternativeInstance("piped", "https://pipedapi.kavin.rocks", "youtube"),
    AlternativeInstance("piped-in", "https://pipedapi.in.projectsegfau.lt", "youtube"),
    AlternativeInstance("piped-admin", "https://pipedapi.adminforge.de", "youtube"),
]

INVIDIOUS_INSTANCES = [
    AlternativeInstance("invidious", "https://invidious.io.lol", "youtube"),
    AlternativeInstance("invidious-in", "https://invidious.projectsegfau.lt", "youtube"),
    AlternativeInstance("invidious-admin", "https://invidious.adminforge.de", "youtube"),
    AlternativeInstance("yewtu", "https://yewtu.be", "youtube"),
]

PROXITOK_INSTANCES = [
    AlternativeInstance("proxitok", "https://proxitok.pabloferreiro.es", "tiktok"),
    AlternativeInstance("proxitok-in", "https://proxitok.pufe.org", "tiktok"),
]

SCRIBE_INSTANCES = [
    AlternativeInstance("scribe", "https://scribe.rip", "medium"),
    AlternativeInstance("scribe-in", "https://scribe.nobodycan.de", "medium"),
]

WIKILESS_INSTANCES = [
    AlternativeInstance("wikiless", "https://wikiless.org", "wikipedia"),
    AlternativeInstance("wikiless-in", "https://wikiless.pussthecat.org", "wikipedia"),
]

WHOOGLE_INSTANCES = [
    AlternativeInstance("whoogle", "https://whoogle.privacy.com.hk", "google"),
    AlternativeInstance("whoogle-in", "https://whoogle.projectsegfau.lt", "google"),
    AlternativeInstance("whoogle-admin", "https://whoogle.adminforge.de", "google"),
]

LINGVA_INSTANCES = [
    AlternativeInstance("lingva", "https://lingva.thedaviddelta.com", "translate"),
    AlternativeInstance("lingva-in", "https://lingva.pussthecat.org", "translate"),
]

RIMGU_INSTANCES = [
    AlternativeInstance("rimgu", "https://rimgu.pussthecat.org", "imgur"),
    AlternativeInstance("rimgu-in", "https://rimgu.pufe.org", "imgur"),
]


# ============================================================================
# Platform Clients
# ============================================================================

class LibredditClient:
    """
    Libreddit/Teddit client for Reddit access.
    
    Features:
    - Subreddit posts
    - User posts
    - Search
    - Comments
    - No authentication required
    """
    
    def __init__(self):
        self.manager = InstanceManager("reddit", LIBREDDIT_INSTANCES)
        self._session: Optional[httpx.AsyncClient] = None
    
    async def _get_session(self) -> httpx.AsyncClient:
        """Get HTTP session"""
        if self._session is None or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                follow_redirects=True
            )
        return self._session
    
    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def get_subreddit_posts(
        self,
        subreddit: str,
        sort: str = "hot",
        limit: int = 25
    ) -> List[Dict[str, Any]]:
        """Get subreddit posts"""
        instance = await self.manager.get_best_instance()
        url = f"{instance.base_url}/r/{subreddit}/{sort}.json?limit={limit}"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(url)
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)
            
            if response.status_code != 200:
                raise IngestionError(f"Libreddit returned {response.status_code}")
            
            data = response.json()
            posts = []
            
            for child in data.get('data', {}).get('children', []):
                post_data = child.get('data', {})
                posts.append({
                    'id': post_data.get('id'),
                    'title': post_data.get('title', ''),
                    'author': post_data.get('author', '[deleted]'),
                    'content': post_data.get('selftext', ''),
                    'url': f"https://reddit.com{post_data.get('permalink', '')}",
                    'score': post_data.get('score', 0),
                    'num_comments': post_data.get('num_comments', 0),
                    'created_utc': post_data.get('created_utc', 0),
                    'subreddit': subreddit,
                    'source': 'libreddit'
                })
            
            logger.info(f"Retrieved {len(posts)} posts from r/{subreddit}")
            return posts
            
        except Exception as e:
            raise IngestionError(f"Failed to get subreddit posts: {e}")
    
    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def get_user_posts(
        self,
        username: str,
        limit: int = 25
    ) -> List[Dict[str, Any]]:
        """Get user posts"""
        instance = await self.manager.get_best_instance()
        url = f"{instance.base_url}/user/{username}/submitted.json?limit={limit}"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(url)
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)
            
            if response.status_code != 200:
                raise IngestionError(f"Libreddit returned {response.status_code}")
            
            data = response.json()
            posts = []
            
            for child in data.get('data', {}).get('children', []):
                post_data = child.get('data', {})
                posts.append({
                    'id': post_data.get('id'),
                    'title': post_data.get('title', ''),
                    'content': post_data.get('selftext', ''),
                    'url': f"https://reddit.com{post_data.get('permalink', '')}",
                    'score': post_data.get('score', 0),
                    'num_comments': post_data.get('num_comments', 0),
                    'created_utc': post_data.get('created_utc', 0),
                    'subreddit': post_data.get('subreddit', ''),
                    'source': 'libreddit'
                })
            
            return posts
            
        except Exception as e:
            raise IngestionError(f"Failed to get user posts: {e}")
    
    async def close(self):
        """Cleanup"""
        if self._session and not self._session.is_closed:
            await self._session.aclose()


class PipedClient:
    """
    Piped client for YouTube access.
    
    Features:
    - Video info
    - Search
    - Trending
    - Channel info
    - No authentication required
    """
    
    def __init__(self):
        self.manager = InstanceManager("youtube", PIPED_INSTANCES)
        self._session: Optional[httpx.AsyncClient] = None
    
    async def _get_session(self) -> httpx.AsyncClient:
        if self._session is None or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                follow_redirects=True
            )
        return self._session
    
    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def get_video_info(self, video_id: str) -> Dict[str, Any]:
        """Get video information"""
        instance = await self.manager.get_best_instance()
        url = f"{instance.base_url}/streams/{video_id}"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(url)
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)
            
            if response.status_code != 200:
                raise IngestionError(f"Piped returned {response.status_code}")
            
            data = response.json()
            
            return {
                'id': video_id,
                'title': data.get('title', ''),
                'description': data.get('description', ''),
                'upload_date': data.get('uploadDate', ''),
                'uploader': data.get('uploader', ''),
                'uploader_url': data.get('uploaderUrl', ''),
                'view_count': data.get('views', 0),
                'like_count': data.get('likes', 0),
                'duration': data.get('duration', 0),
                'thumbnail': data.get('thumbnailUrl', ''),
                'source': 'piped'
            }
            
        except Exception as e:
            raise IngestionError(f"Failed to get video info: {e}")
    
    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def search(
        self,
        query: str,
        filter: str = "videos",
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Search videos"""
        instance = await self.manager.get_best_instance()
        url = f"{instance.base_url}/search?q={quote(query)}&filter={filter}"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(url)
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)
            
            if response.status_code != 200:
                raise IngestionError(f"Piped returned {response.status_code}")
            
            data = response.json()
            results = []
            
            for item in data.get('items', [])[:limit]:
                if item.get('type') == 'stream':
                    results.append({
                        'id': item.get('url', '').split('=')[-1],
                        'title': item.get('title', ''),
                        'uploader': item.get('uploaderName', ''),
                        'views': item.get('views', 0),
                        'duration': item.get('duration', 0),
                        'thumbnail': item.get('thumbnail', ''),
                        'uploaded': item.get('uploaded', ''),
                        'source': 'piped'
                    })
            
            return results
            
        except Exception as e:
            raise IngestionError(f"Search failed: {e}")
    
    async def close(self):
        if self._session and not self._session.is_closed:
            await self._session.aclose()


class ProxiTokClient:
    """
    ProxiTok client for TikTok access.
    
    Features:
    - User videos
    - User info
    - Search
    - No authentication required
    """
    
    def __init__(self):
        self.manager = InstanceManager("tiktok", PROXITOK_INSTANCES)
        self._session: Optional[httpx.AsyncClient] = None
    
    async def _get_session(self) -> httpx.AsyncClient:
        if self._session is None or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                follow_redirects=True
            )
        return self._session
    
    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def get_user_videos(
        self,
        username: str,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Get user videos"""
        instance = await self.manager.get_best_instance()
        url = f"{instance.base_url}/@{username}"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(url)
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)
            
            if response.status_code != 200:
                raise IngestionError(f"ProxiTok returned {response.status_code}")
            
            soup = BeautifulSoup(response.text, 'html.parser')
            videos = []
            
            for video_div in soup.find_all('div', class_='video', limit=limit):
                video_data = self._parse_video_html(video_div)
                if video_data:
                    videos.append(video_data)
            
            return videos
            
        except Exception as e:
            raise IngestionError(f"Failed to get user videos: {e}")
    
    def _parse_video_html(self, video_div) -> Optional[Dict[str, Any]]:
        """Parse video HTML"""
        try:
            link_elem = video_div.find('a', class_='video-link')
            if not link_elem:
                return None
            
            video_id = link_elem.get('href', '').split('/video/')[-1] if '/video/' in link_elem.get('href', '') else None
            
            desc_elem = video_div.find('div', class_='video-description')
            stats = video_div.find_all('div', class_='video-stat')
            
            return {
                'id': video_id,
                'description': desc_elem.get_text(strip=True) if desc_elem else '',
                'views': int(stats[0].get_text().replace(',', '')) if len(stats) > 0 else 0,
                'likes': int(stats[1].get_text().replace(',', '')) if len(stats) > 1 else 0,
                'comments': int(stats[2].get_text().replace(',', '')) if len(stats) > 2 else 0,
                'shares': int(stats[3].get_text().replace(',', '')) if len(stats) > 3 else 0,
                'url': urljoin(self.manager.instances[list(self.manager.instances.keys())[0]].base_url, link_elem.get('href', '')),
                'source': 'proxitok'
            }
        except:
            return None
    
    async def close(self):
        if self._session and not self._session.is_closed:
            await self._session.aclose()


class ScribeClient:
    """
    Scribe client for Medium article access.
    
    Features:
    - Article reading
    - Author info
    - No authentication required
    """
    
    def __init__(self):
        self.manager = InstanceManager("medium", SCRIBE_INSTANCES)
        self._session: Optional[httpx.AsyncClient] = None
    
    async def _get_session(self) -> httpx.AsyncClient:
        if self._session is None or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                follow_redirects=True
            )
        return self._session
    
    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def get_article(self, url: str) -> Dict[str, Any]:
        """Get Medium article via Scribe"""
        instance = await self.manager.get_best_instance()
        
        # Extract Medium URL from original URL
        medium_url = url.replace("medium.com", f"{instance.base_url}")
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(medium_url)
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)
            
            if response.status_code != 200:
                raise IngestionError(f"Scribe returned {response.status_code}")
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract article content
            title = soup.find('h1').get_text(strip=True) if soup.find('h1') else ''
            content = soup.find('article').get_text(strip=True) if soup.find('article') else ''
            author = soup.find('a', class_='author').get_text(strip=True) if soup.find('a', class_='author') else ''
            date = soup.find('time').get('datetime', '') if soup.find('time') else ''
            
            return {
                'title': title,
                'content': content,
                'author': author,
                'published_date': date,
                'url': url,
                'source': 'scribe'
            }
            
        except Exception as e:
            raise IngestionError(f"Failed to get article: {e}")
    
    async def close(self):
        if self._session and not self._session.is_closed:
            await self._session.aclose()


class WhoogleClient:
    """
    Whoogle client for Google Search access.
    
    Features:
    - Web search
    - Image search
    - News search
    - No tracking
    """
    
    def __init__(self):
        self.manager = InstanceManager("google", WHOOGLE_INSTANCES)
        self._session: Optional[httpx.AsyncClient] = None
    
    async def _get_session(self) -> httpx.AsyncClient:
        if self._session is None or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                follow_redirects=True
            )
        return self._session
    
    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def search(
        self,
        query: str,
        search_type: str = "search",
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Search web"""
        instance = await self.manager.get_best_instance()
        url = f"{instance.base_url}/{search_type}?q={quote(query)}&num={limit}"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(url)
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)
            
            if response.status_code != 200:
                raise IngestionError(f"Whoogle returned {response.status_code}")
            
            soup = BeautifulSoup(response.text, 'html.parser')
            results = []
            
            for result_div in soup.find_all('div', class_='result-result'):
                link = result_div.find('a')
                if link:
                    results.append({
                        'title': link.get_text(strip=True),
                        'url': link.get('href', ''),
                        'snippet': result_div.get_text(strip=True),
                        'source': 'whoogle'
                    })
            
            return results[:limit]
            
        except Exception as e:
            raise IngestionError(f"Search failed: {e}")
    
    async def close(self):
        if self._session and not self._session.is_closed:
            await self._session.aclose()


class LingvaClient:
    """
    Lingva client for Google Translate access.
    
    Features:
    - Text translation
    - Language detection
    - No tracking
    """
    
    def __init__(self):
        self.manager = InstanceManager("translate", LINGVA_INSTANCES)
        self._session: Optional[httpx.AsyncClient] = None
    
    async def _get_session(self) -> httpx.AsyncClient:
        if self._session is None or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                follow_redirects=True
            )
        return self._session
    
    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=10.0)
    async def translate(
        self,
        text: str,
        target_lang: str = "en",
        source_lang: str = "auto"
    ) -> Dict[str, Any]:
        """Translate text"""
        instance = await self.manager.get_best_instance()
        url = f"{instance.base_url}/api/v1/{source_lang}/{target_lang}/{quote(text)}"
        
        try:
            session = await self._get_session()
            start_time = time.time()
            
            response = await session.get(url)
            latency = time.time() - start_time
            instance.update_metrics(response.status_code == 200, latency)
            
            if response.status_code != 200:
                raise IngestionError(f"Lingva returned {response.status_code}")
            
            data = response.json()
            
            return {
                'translated_text': data.get('translation', ''),
                'source_language': data.get('source', source_lang),
                'target_language': target_lang,
                'original_text': text,
                'source': 'lingva'
            }
            
        except Exception as e:
            raise IngestionError(f"Translation failed: {e}")
    
    async def close(self):
        if self._session and not self._session.is_closed:
            await self._session.aclose()


# ============================================================================
# Factory Functions
# ============================================================================

def get_libreddit_client() -> LibredditClient:
    """Get Libreddit client"""
    return LibredditClient()

def get_piped_client() -> PipedClient:
    """Get Piped client"""
    return PipedClient()

def get_proxitok_client() -> ProxiTokClient:
    """Get ProxiTok client"""
    return ProxiTokClient()

def get_scribe_client() -> ScribeClient:
    """Get Scribe client"""
    return ScribeClient()

def get_whoogle_client() -> WhoogleClient:
    """Get Whoogle client"""
    return WhoogleClient()

def get_lingva_client() -> LingvaClient:
    """Get Lingva client"""
    return LingvaClient()


# ============================================================================
# Unified Client
# ============================================================================

class AlternativeFrontendClient:
    """
    Unified client for all alternative frontends.
    
    Usage:
        client = AlternativeFrontendClient()
        
        # Reddit
        posts = await client.reddit.get_subreddit_posts("python")
        
        # YouTube
        videos = await client.youtube.search("python tutorial")
        
        # TikTok
        videos = await client.tiktok.get_user_videos("user")
        
        # Medium
        article = await client.medium.get_article("https://medium.com/...")
        
        # Search
        results = await client.search.web("query")
        
        # Translate
        translation = await client.translate.translate("text", "en", "es")
    """
    
    def __init__(self):
        self.reddit = get_libreddit_client()
        self.youtube = get_piped_client()
        self.tiktok = get_proxitok_client()
        self.medium = get_scribe_client()
        self.search = get_whoogle_client()
        self.translate = get_lingva_client()
    
    async def close(self):
        """Close all clients"""
        await asyncio.gather(
            self.reddit.close(),
            self.youtube.close(),
            self.tiktok.close(),
            self.medium.close(),
            self.search.close(),
            self.translate.close(),
            return_exceptions=True
        )


# Singleton instance
_alternative_client: Optional[AlternativeFrontendClient] = None


def get_alternative_client() -> AlternativeFrontendClient:
    """Get or create alternative client singleton"""
    global _alternative_client
    if _alternative_client is None:
        _alternative_client = AlternativeFrontendClient()
    return _alternative_client
