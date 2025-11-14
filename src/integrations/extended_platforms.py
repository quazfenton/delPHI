"""
delPHI Oracle - Extended Platform Integrations
Support for YouTube alternatives, Reddit alternatives, and other privacy-focused services
"""

import httpx
from typing import List, Dict, Optional, Any
from dataclasses import dataclass

from ..core.config import config
from ..core.logging import logger, monitor_performance


@dataclass
class VideoInfo:
    """Video information from alternative frontends"""
    video_id: str
    title: str
    author: str
    description: str
    views: int
    published: str
    duration: int


class PipedIntegration:
    """Piped (YouTube alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('piped', {}).get('instance_url', 'https://pipedapi.kavin.rocks')
    
    @monitor_performance("piped_video")
    async def get_video(self, video_id: str) -> Optional[VideoInfo]:
        """Get video information"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.instance_url}/streams/{video_id}")
                if response.status_code == 200:
                    data = response.json()
                    return VideoInfo(
                        video_id=video_id,
                        title=data.get('title', ''),
                        author=data.get('uploader', ''),
                        description=data.get('description', ''),
                        views=data.get('views', 0),
                        published=data.get('uploadDate', ''),
                        duration=data.get('duration', 0)
                    )
        except Exception as e:
            logger.error("Piped video fetch failed", error=str(e))
        return None
    
    async def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Search videos"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.instance_url}/search", params={'q': query, 'filter': 'videos'})
                if response.status_code == 200:
                    results = response.json().get('items', [])
                    return results[:limit]
        except Exception as e:
            logger.error("Piped search failed", error=str(e))
        return []


class LibredditIntegration:
    """Libreddit (Reddit alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('libreddit', {}).get('instance_url', 'https://libreddit.spike.codes')
    
    @monitor_performance("libreddit_fetch")
    async def get_subreddit_posts(self, subreddit: str, sort: str = 'hot', limit: int = 25) -> List[Dict[str, Any]]:
        """Get posts from subreddit"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.instance_url}/r/{subreddit}/{sort}.json")
                if response.status_code == 200:
                    data = response.json()
                    posts = data.get('data', {}).get('children', [])
                    return [
                        {
                            'id': post['data']['id'],
                            'title': post['data']['title'],
                            'author': post['data']['author'],
                            'score': post['data']['score'],
                            'url': post['data']['url'],
                            'created': post['data']['created_utc']
                        }
                        for post in posts[:limit]
                    ]
        except Exception as e:
            logger.error("Libreddit fetch failed", error=str(e))
        return []


class WhoogleIntegration:
    """Whoogle (Google Search alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('whoogle', {}).get('instance_url', 'https://whoogle.sdf.org')
    
    @monitor_performance("whoogle_search")
    async def search(self, query: str) -> List[Dict[str, Any]]:
        """Search using Whoogle"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.instance_url}/search", params={'q': query})
                if response.status_code == 200:
                    # Parse HTML response (simplified)
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(response.text, 'html.parser')
                    results = []
                    for result in soup.select('.result')[:10]:
                        title_elem = result.select_one('h3')
                        link_elem = result.select_one('a')
                        if title_elem and link_elem:
                            results.append({
                                'title': title_elem.get_text(),
                                'url': link_elem.get('href', ''),
                                'snippet': result.get_text()[:200]
                            })
                    return results
        except Exception as e:
            logger.error("Whoogle search failed", error=str(e))
        return []


class LingvaIntegration:
    """Lingva Translate (Google Translate alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('lingva', {}).get('instance_url', 'https://lingva.ml')
    
    @monitor_performance("lingva_translate")
    async def translate(self, text: str, source: str = 'auto', target: str = 'en') -> Optional[str]:
        """Translate text"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.instance_url}/api/v1/{source}/{target}/{text}")
                if response.status_code == 200:
                    data = response.json()
                    return data.get('translation')
        except Exception as e:
            logger.error("Lingva translate failed", error=str(e))
        return None


class ScribeIntegration:
    """Scribe (Medium alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('scribe', {}).get('instance_url', 'https://scribe.rip')
    
    @monitor_performance("scribe_fetch")
    async def get_article(self, medium_url: str) -> Optional[Dict[str, Any]]:
        """Get article from Medium URL"""
        try:
            # Convert Medium URL to Scribe URL
            scribe_url = medium_url.replace('medium.com', 'scribe.rip')
            async with httpx.AsyncClient() as client:
                response = await client.get(scribe_url)
                if response.status_code == 200:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(response.text, 'html.parser')
                    title = soup.select_one('h1')
                    content = soup.select_one('article')
                    return {
                        'title': title.get_text() if title else '',
                        'content': content.get_text() if content else '',
                        'url': scribe_url
                    }
        except Exception as e:
            logger.error("Scribe fetch failed", error=str(e))
        return None


class WikilessIntegration:
    """Wikiless (Wikipedia alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('wikiless', {}).get('instance_url', 'https://wikiless.org')
    
    @monitor_performance("wikiless_fetch")
    async def get_article(self, title: str, lang: str = 'en') -> Optional[Dict[str, Any]]:
        """Get Wikipedia article"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.instance_url}/wiki/{title}", params={'lang': lang})
                if response.status_code == 200:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(response.text, 'html.parser')
                    content = soup.select_one('#mw-content-text')
                    return {
                        'title': title,
                        'content': content.get_text() if content else '',
                        'url': f"{self.instance_url}/wiki/{title}"
                    }
        except Exception as e:
            logger.error("Wikiless fetch failed", error=str(e))
        return None


class ProxiTokIntegration:
    """ProxiTok (TikTok alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('proxitok', {}).get('instance_url', 'https://proxitok.pabloferreiro.es')
    
    @monitor_performance("proxitok_fetch")
    async def get_user_videos(self, username: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Get user's videos"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.instance_url}/@{username}")
                if response.status_code == 200:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(response.text, 'html.parser')
                    videos = []
                    for video in soup.select('.video-item')[:limit]:
                        title_elem = video.select_one('.video-title')
                        link_elem = video.select_one('a')
                        if title_elem and link_elem:
                            videos.append({
                                'title': title_elem.get_text(),
                                'url': self.instance_url + link_elem.get('href', ''),
                                'username': username
                            })
                    return videos
        except Exception as e:
            logger.error("ProxiTok fetch failed", error=str(e))
        return []


class TedditIntegration:
    """Teddit (Reddit alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('teddit', {}).get('instance_url', 'https://teddit.net')
    
    @monitor_performance("teddit_fetch")
    async def get_subreddit_posts(self, subreddit: str, sort: str = 'hot') -> List[Dict[str, Any]]:
        """Get posts from subreddit"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.instance_url}/r/{subreddit}?api&sort={sort}")
                if response.status_code == 200:
                    data = response.json()
                    return [
                        {
                            'id': post.get('id'),
                            'title': post.get('title'),
                            'author': post.get('author'),
                            'score': post.get('score', 0),
                            'url': post.get('url'),
                            'created': post.get('created')
                        }
                        for post in data
                    ]
        except Exception as e:
            logger.error("Teddit fetch failed", error=str(e))
        return []


class BibliogramIntegration:
    """Bibliogram (Instagram alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('bibliogram', {}).get('instance_url', 'https://bibliogram.art')
    
    @monitor_performance("bibliogram_fetch")
    async def get_user_posts(self, username: str, limit: int = 12) -> List[Dict[str, Any]]:
        """Get user's Instagram posts"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.instance_url}/u/{username}")
                if response.status_code == 200:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(response.text, 'html.parser')
                    posts = []
                    for post in soup.select('.post')[:limit]:
                        img = post.select_one('img')
                        link = post.select_one('a')
                        if img and link:
                            posts.append({
                                'image_url': img.get('src', ''),
                                'post_url': self.instance_url + link.get('href', ''),
                                'alt': img.get('alt', '')
                            })
                    return posts
        except Exception as e:
            logger.error("Bibliogram fetch failed", error=str(e))
        return []


class SearXNGIntegration:
    """SearXNG (metasearch engine) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('searxng', {}).get('instance_url', 'https://searx.be')
    
    @monitor_performance("searxng_search")
    async def search(self, query: str, categories: str = 'general') -> List[Dict[str, Any]]:
        """Search using SearXNG"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.instance_url}/search",
                    params={'q': query, 'format': 'json', 'categories': categories}
                )
                if response.status_code == 200:
                    data = response.json()
                    return [
                        {
                            'title': r.get('title'),
                            'url': r.get('url'),
                            'content': r.get('content', '')[:200],
                            'engine': r.get('engine')
                        }
                        for r in data.get('results', [])[:10]
                    ]
        except Exception as e:
            logger.error("SearXNG search failed", error=str(e))
        return []


class SimplyTranslateIntegration:
    """SimplyTranslate (multi-engine translator) integration"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('simplytranslate', {}).get('instance_url', 'https://simplytranslate.org')
    
    @monitor_performance("simplytranslate")
    async def translate(self, text: str, source: str = 'auto', target: str = 'en', engine: str = 'google') -> Optional[str]:
        """Translate text using multiple engines"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.instance_url}/api/translate",
                    params={'text': text, 'from': source, 'to': target, 'engine': engine}
                )
                if response.status_code == 200:
                    data = response.json()
                    return data.get('translated-text')
        except Exception as e:
            logger.error("SimplyTranslate failed", error=str(e))
        return None


class UnifiedFrontendClient:
    """Unified client for all alternative frontends"""
    
    def __init__(self):
        self.piped = PipedIntegration()
        self.libreddit = LibredditIntegration()
        self.teddit = TedditIntegration()
        self.whoogle = WhoogleIntegration()
        self.searxng = SearXNGIntegration()
        self.lingva = LingvaIntegration()
        self.simplytranslate = SimplyTranslateIntegration()
        self.scribe = ScribeIntegration()
        self.wikiless = WikilessIntegration()
        self.proxitok = ProxiTokIntegration()
        self.bibliogram = BibliogramIntegration()
    
    async def search_all(self, query: str) -> Dict[str, List[Dict[str, Any]]]:
        """Search across multiple platforms"""
        results = {}
        
        try:
            results['videos'] = await self.piped.search(query, limit=5)
        except:
            results['videos'] = []
        
        try:
            results['web_whoogle'] = await self.whoogle.search(query)
        except:
            results['web_whoogle'] = []
        
        try:
            results['web_searxng'] = await self.searxng.search(query)
        except:
            results['web_searxng'] = []
        
        return results
    
    async def translate_content(self, text: str, target_lang: str = 'en', engine: str = 'lingva') -> Optional[str]:
        """Translate content using multiple engines"""
        if engine == 'lingva':
            return await self.lingva.translate(text, target=target_lang)
        elif engine == 'simplytranslate':
            return await self.simplytranslate.translate(text, target=target_lang)
        return None
    
    async def get_reddit_posts(self, subreddit: str, source: str = 'libreddit') -> List[Dict[str, Any]]:
        """Get Reddit posts from multiple frontends"""
        if source == 'libreddit':
            return await self.libreddit.get_subreddit_posts(subreddit)
        elif source == 'teddit':
            return await self.teddit.get_subreddit_posts(subreddit)
        return []


# Export instances
piped = PipedIntegration()
libreddit = LibredditIntegration()
teddit = TedditIntegration()
whoogle = WhoogleIntegration()
searxng = SearXNGIntegration()
lingva = LingvaIntegration()
simplytranslate = SimplyTranslateIntegration()
scribe = ScribeIntegration()
wikiless = WikilessIntegration()
proxitok = ProxiTokIntegration()
bibliogram = BibliogramIntegration()
unified_client = UnifiedFrontendClient()
