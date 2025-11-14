"""
delPHI Oracle - Multi-Platform Integrations
Support for Mastodon, Pixelfed, Lemmy, Invidious
"""

import asyncio
from typing import List, Dict, Optional, Any
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..core.config import config, get_api_key
from ..core.logging import logger, monitor_performance, ProcessingError


@dataclass
class PostResult:
    """Result of posting to a platform"""
    success: bool
    platform: str
    post_id: Optional[str]
    url: Optional[str]
    error: Optional[str]


class MastodonIntegration:
    """Mastodon/Fediverse integration"""
    
    def __init__(self, instance_url: Optional[str] = None, access_token: Optional[str] = None):
        self.instance_url = instance_url or config.get('mastodon', {}).get('instance_url', 'https://mastodon.social')
        self.access_token = access_token or get_api_key('mastodon_access_token')
        
        if not self.access_token:
            logger.warning("Mastodon access token not configured")
    
    @monitor_performance("mastodon_post")
    async def post(self, content: str, media_paths: Optional[List[str]] = None) -> PostResult:
        """Post to Mastodon"""
        if not self.access_token:
            return PostResult(False, 'mastodon', None, None, 'No access token')
        
        headers = {'Authorization': f'Bearer {self.access_token}'}
        
        try:
            # Upload media if provided
            media_ids = []
            if media_paths:
                for media_path in media_paths:
                    media_id = await self._upload_media(media_path, headers)
                    if media_id:
                        media_ids.append(media_id)
            
            # Post status
            async with httpx.AsyncClient() as client:
                data = {'status': content}
                if media_ids:
                    data['media_ids'] = media_ids
                
                response = await client.post(
                    f"{self.instance_url}/api/v1/statuses",
                    headers=headers,
                    json=data
                )
                
                if response.status_code in [200, 201]:
                    result = response.json()
                    logger.info("Mastodon post successful", post_id=result.get('id'))
                    return PostResult(True, 'mastodon', result.get('id'), result.get('url'), None)
                else:
                    logger.error("Mastodon post failed", status=response.status_code)
                    return PostResult(False, 'mastodon', None, None, f"HTTP {response.status_code}")
                    
        except Exception as e:
            logger.error("Mastodon post error", error=str(e))
            return PostResult(False, 'mastodon', None, None, str(e))
    
    async def _upload_media(self, media_path: str, headers: Dict) -> Optional[str]:
        """Upload media to Mastodon"""
        try:
            async with httpx.AsyncClient() as client:
                with open(media_path, 'rb') as f:
                    files = {'file': f}
                    response = await client.post(
                        f"{self.instance_url}/api/v1/media",
                        headers=headers,
                        files=files
                    )
                    
                    if response.status_code in [200, 201]:
                        return response.json().get('id')
        except Exception as e:
            logger.error("Media upload failed", error=str(e))
        return None


class PixelfedIntegration:
    """Pixelfed (image-focused Fediverse) integration"""
    
    def __init__(self, instance_url: Optional[str] = None, access_token: Optional[str] = None):
        self.instance_url = instance_url or config.get('pixelfed', {}).get('instance_url', 'https://pixelfed.social')
        self.access_token = access_token or get_api_key('pixelfed_access_token')
    
    @monitor_performance("pixelfed_post")
    async def post_image(self, image_path: str, caption: str) -> PostResult:
        """Post image to Pixelfed"""
        if not self.access_token:
            return PostResult(False, 'pixelfed', None, None, 'No access token')
        
        headers = {'Authorization': f'Bearer {self.access_token}'}
        
        try:
            # Upload media
            async with httpx.AsyncClient() as client:
                with open(image_path, 'rb') as f:
                    files = {'file': f}
                    response = await client.post(
                        f"{self.instance_url}/api/v1/media",
                        headers=headers,
                        files=files
                    )
                    
                    if response.status_code not in [200, 201]:
                        return PostResult(False, 'pixelfed', None, None, 'Media upload failed')
                    
                    media_id = response.json().get('id')
                
                # Create post
                response = await client.post(
                    f"{self.instance_url}/api/v1/statuses",
                    headers=headers,
                    json={'status': caption, 'media_ids': [media_id]}
                )
                
                if response.status_code in [200, 201]:
                    result = response.json()
                    logger.info("Pixelfed post successful", post_id=result.get('id'))
                    return PostResult(True, 'pixelfed', result.get('id'), result.get('url'), None)
                else:
                    return PostResult(False, 'pixelfed', None, None, f"HTTP {response.status_code}")
                    
        except Exception as e:
            logger.error("Pixelfed post error", error=str(e))
            return PostResult(False, 'pixelfed', None, None, str(e))


class LemmyIntegration:
    """Lemmy (Reddit alternative) integration"""
    
    def __init__(self, instance_url: Optional[str] = None, jwt_token: Optional[str] = None):
        self.instance_url = instance_url or config.get('lemmy', {}).get('instance_url', 'https://lemmy.ml')
        self.jwt_token = jwt_token or get_api_key('lemmy_jwt')
    
    @monitor_performance("lemmy_post")
    async def create_post(self, community_id: int, title: str, body: str, url: Optional[str] = None) -> PostResult:
        """Create post on Lemmy"""
        if not self.jwt_token:
            return PostResult(False, 'lemmy', None, None, 'No JWT token')
        
        try:
            async with httpx.AsyncClient() as client:
                data = {
                    'community_id': community_id,
                    'name': title,
                    'body': body,
                    'auth': self.jwt_token
                }
                if url:
                    data['url'] = url
                
                response = await client.post(
                    f"{self.instance_url}/api/v3/post",
                    json=data
                )
                
                if response.status_code == 200:
                    result = response.json()
                    post_id = result.get('post_view', {}).get('post', {}).get('id')
                    logger.info("Lemmy post successful", post_id=post_id)
                    return PostResult(True, 'lemmy', str(post_id), None, None)
                else:
                    return PostResult(False, 'lemmy', None, None, f"HTTP {response.status_code}")
                    
        except Exception as e:
            logger.error("Lemmy post error", error=str(e))
            return PostResult(False, 'lemmy', None, None, str(e))
    
    async def get_community_id(self, community_name: str) -> Optional[int]:
        """Get community ID by name"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.instance_url}/api/v3/community",
                    params={'name': community_name}
                )
                
                if response.status_code == 200:
                    return response.json().get('community_view', {}).get('community', {}).get('id')
        except Exception as e:
            logger.error("Failed to get community ID", error=str(e))
        return None


class InvidiousIntegration:
    """Invidious (YouTube alternative) integration - read-only"""
    
    def __init__(self, instance_url: Optional[str] = None):
        self.instance_url = instance_url or config.get('invidious', {}).get('instance_url', 'https://invidious.io')
    
    @monitor_performance("invidious_fetch")
    async def get_video_info(self, video_id: str) -> Optional[Dict[str, Any]]:
        """Fetch video information"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.instance_url}/api/v1/videos/{video_id}"
                )
                
                if response.status_code == 200:
                    data = response.json()
                    return {
                        'title': data.get('title'),
                        'description': data.get('description'),
                        'author': data.get('author'),
                        'views': data.get('viewCount'),
                        'published': data.get('published'),
                        'length': data.get('lengthSeconds')
                    }
        except Exception as e:
            logger.error("Invidious fetch error", error=str(e))
        return None
    
    async def search_videos(self, query: str, max_results: int = 10) -> List[Dict[str, Any]]:
        """Search videos"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.instance_url}/api/v1/search",
                    params={'q': query, 'type': 'video'}
                )
                
                if response.status_code == 200:
                    results = response.json()
                    return [
                        {
                            'video_id': r.get('videoId'),
                            'title': r.get('title'),
                            'author': r.get('author'),
                            'views': r.get('viewCount'),
                            'published': r.get('published')
                        }
                        for r in results[:max_results]
                    ]
        except Exception as e:
            logger.error("Invidious search error", error=str(e))
        return []


class MultiPlatformPoster:
    """Post to multiple platforms simultaneously"""
    
    def __init__(self):
        self.mastodon = MastodonIntegration()
        self.pixelfed = PixelfedIntegration()
        self.lemmy = LemmyIntegration()
    
    async def post_to_all(self, content: str, platforms: List[str]) -> Dict[str, PostResult]:
        """Post to multiple platforms"""
        tasks = []
        
        if 'mastodon' in platforms:
            tasks.append(('mastodon', self.mastodon.post(content)))
        
        if 'pixelfed' in platforms and Path(content).exists():
            tasks.append(('pixelfed', self.pixelfed.post_image(content, 'Posted via delPHI')))
        
        results = {}
        for platform, task in tasks:
            try:
                result = await task
                results[platform] = result
            except Exception as e:
                logger.error("Multi-platform post failed", platform=platform, error=str(e))
                results[platform] = PostResult(False, platform, None, None, str(e))
        
        return results


# Export instances
mastodon = MastodonIntegration()
pixelfed = PixelfedIntegration()
lemmy = LemmyIntegration()
invidious = InvidiousIntegration()
multi_poster = MultiPlatformPoster()
