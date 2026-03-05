"""
delPHI Oracle - Unified Platform Integration Layer
Provides a consistent interface for posting to multiple social media platforms

Supports:
- Mastodon (Fediverse)
- Bluesky (AT Protocol)
- Threads (Meta)
- LinkedIn
- Reddit
- Discord
- Twitter/X (official API)
- Pixelfed
- Lemmy
"""

import asyncio
from abc import ABC, abstractmethod
from typing import List, Dict, Optional, Any, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
import json
import re
import hashlib

import httpx

from ..core.config import config, get_api_key
from ..core.logging import logger, monitor_performance, ProcessingError
from ..core.production_utils import prod, retry_on_failure


class PlatformType(Enum):
    """Supported platform types"""
    MASTODON = "mastodon"
    BLUESKY = "bluesky"
    THREADS = "threads"
    LINKEDIN = "linkedin"
    REDDIT = "reddit"
    DISCORD = "discord"
    TWITTER = "twitter"
    PIXELFED = "pixelfed"
    LEMMY = "lemmy"


class PostType(Enum):
    """Types of posts supported"""
    TEXT = "text"
    IMAGE = "image"
    VIDEO = "video"
    LINK = "link"
    POLL = "poll"
    THREAD = "thread"  # Multiple connected posts


@dataclass
class PlatformCapabilities:
    """Capabilities of a platform"""
    max_text_length: int
    supports_images: bool
    supports_videos: bool
    supports_links: bool
    supports_polls: bool
    supports_threads: bool
    max_images: int = 0
    max_video_duration_seconds: int = 0
    requires_title: bool = False  # Like Reddit/LinkedIn articles
    supports_scheduling: bool = False
    supports_analytics: bool = False


@dataclass
class PostResult:
    """Result of posting to a platform"""
    success: bool
    platform: str
    post_id: Optional[str] = None
    url: Optional[str] = None
    error: Optional[str] = None
    platform_response: Optional[Dict] = None
    posted_at: Optional[datetime] = None
    engagement: Dict[str, int] = field(default_factory=dict)
    
    def __post_init__(self):
        if self.posted_at is None:
            self.posted_at = datetime.utcnow()


@dataclass
class MediaAttachment:
    """Media attachment for posts"""
    type: str  # image, video, gif
    path: Optional[str] = None  # Local file path
    url: Optional[str] = None  # Remote URL
    alt_text: Optional[str] = None  # Accessibility description
    data: Optional[bytes] = None  # Raw binary data
    
    def __post_init__(self):
        if not self.path and not self.url and not self.data:
            raise ValueError("Must provide path, url, or data for media attachment")


@dataclass
class PostContent:
    """Standardized post content for all platforms"""
    text: str
    media: Optional[List[MediaAttachment]] = None
    title: Optional[str] = None  # For Reddit/LinkedIn articles
    link_url: Optional[str] = None  # Link to share
    poll_options: Optional[List[str]] = None  # Poll choices
    poll_duration_hours: int = 24
    scheduled_time: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def validate(self, capabilities: PlatformCapabilities) -> Tuple[bool, Optional[str]]:
        """Validate post content against platform capabilities"""
        # Check text length
        if len(self.text) > capabilities.max_text_length:
            return False, f"Text exceeds maximum length of {capabilities.max_text_length} characters"
        
        # Check title requirement
        if capabilities.requires_title and not self.title:
            return False, "This platform requires a title"
        
        # Check media support
        if self.media:
            if not capabilities.supports_images and all(m.type == 'image' for m in self.media):
                return False, "This platform does not support images"
            if len(self.media) > capabilities.max_images:
                return False, f"Maximum {capabilities.max_images} images allowed"
        
        # Check poll support
        if self.poll_options and not capabilities.supports_polls:
            return False, "This platform does not support polls"
        
        return True, None


class PlatformPoster(ABC):
    """Abstract base class for all platform posters"""
    
    def __init__(self):
        self._session: Optional[httpx.AsyncClient] = None
        self._capabilities: Optional[PlatformCapabilities] = None
        self._authenticated: bool = False
    
    @property
    @abstractmethod
    def platform_type(self) -> PlatformType:
        """Return the platform type"""
        pass
    
    @property
    @abstractmethod
    def capabilities(self) -> PlatformCapabilities:
        """Return platform capabilities"""
        pass
    
    @abstractmethod
    async def authenticate(self) -> bool:
        """Authenticate with the platform"""
        pass
    
    @abstractmethod
    async def post(self, content: PostContent) -> PostResult:
        """Post content to the platform"""
        pass
    
    async def get_session(self) -> httpx.AsyncClient:
        """Get or create HTTP session"""
        if not self._session or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=30.0,
                headers={
                    "User-Agent": "delPHI-Oracle/5.0 (Unified Platform Poster)",
                    "Accept": "application/json"
                }
            )
        return self._session
    
    async def close(self):
        """Close HTTP session"""
        if self._session and not self._session.is_closed:
            await self._session.aclose()
    
    async def health_check(self) -> bool:
        """Check if platform is accessible"""
        try:
            session = await self.get_session()
            response = await session.get(self._get_health_endpoint())
            return response.status_code == 200
        except:
            return False
    
    def _get_health_endpoint(self) -> str:
        """Return health check endpoint URL"""
        return "https://api.twitter.com/2/healthcheck"  # Default, override in subclasses
    
    def _validate_content(self, content: PostContent) -> Tuple[bool, Optional[str]]:
        """Validate content for this platform"""
        return content.validate(self.capabilities)


class MastodonPoster(PlatformPoster):
    """Mastodon/Fediverse poster"""
    
    def __init__(self, instance_url: Optional[str] = None, access_token: Optional[str] = None):
        super().__init__()
        self.instance_url = instance_url or config.get('mastodon', {}).get(
            'instance_url', 'https://mastodon.social'
        )
        self.access_token = access_token or get_api_key('mastodon_access_token')
        self._authenticated = bool(self.access_token)
    
    @property
    def platform_type(self) -> PlatformType:
        return PlatformType.MASTODON
    
    @property
    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            max_text_length=500,  # Can be more on some instances
            supports_images=True,
            supports_videos=True,
            supports_links=True,
            supports_polls=True,
            supports_threads=True,
            max_images=4,
            max_video_duration_seconds=120,
            supports_scheduling=True,
            supports_analytics=True
        )
    
    async def authenticate(self) -> bool:
        """Verify credentials"""
        if not self.access_token:
            return False
        
        try:
            session = await self.get_session()
            response = await session.get(
                f"{self.instance_url}/api/v1/accounts/verify_credentials",
                headers={"Authorization": f"Bearer {self.access_token}"}
            )
            self._authenticated = response.status_code == 200
            return self._authenticated
        except Exception as e:
            logger.error("Mastodon authentication failed", error=str(e))
            return False
    
    @monitor_performance("mastodon_post")
    @retry_on_failure(max_retries=3, delay=1.0)
    async def post(self, content: PostContent) -> PostResult:
        """Post to Mastodon"""
        if not self._authenticated:
            if not await self.authenticate():
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error="Authentication failed"
                )
        
        # Validate content
        valid, error_msg = self._validate_content(content)
        if not valid:
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=error_msg
            )
        
        try:
            session = await self.get_session()
            headers = {"Authorization": f"Bearer {self.access_token}"}
            
            # Upload media if provided
            media_ids = []
            if content.media:
                for media in content.media:
                    media_id = await self._upload_media(media, headers)
                    if media_id:
                        media_ids.append(media_id)
            
            # Prepare post data
            data = {
                'status': content.text,
                'visibility': content.metadata.get('visibility', 'public')
            }
            
            if media_ids:
                data['media_ids'] = media_ids
            
            if content.link_url:
                data['status'] += f"\n\n{content.link_url}"
            
            # Add poll if provided
            if content.poll_options:
                data['poll'] = json.dumps({
                    'options': content.poll_options,
                    'expires_in': content.poll_duration_hours * 3600
                })
            
            # Post status
            response = await session.post(
                f"{self.instance_url}/api/v1/statuses",
                headers=headers,
                json=data
            )
            
            if response.status_code in [200, 201]:
                result = response.json()
                return PostResult(
                    success=True,
                    platform=self.platform_type.value,
                    post_id=str(result.get('id')),
                    url=result.get('url'),
                    platform_response=result
                )
            else:
                error_data = response.json() if response.text else {}
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error=f"HTTP {response.status_code}: {error_data.get('error', 'Unknown error')}"
                )
        
        except Exception as e:
            logger.error("Mastodon post failed", error=str(e))
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=str(e)
            )
    
    async def _upload_media(self, media: MediaAttachment, headers: Dict) -> Optional[str]:
        """Upload media to Mastodon"""
        try:
            session = await self.get_session()
            
            if media.path:
                with open(media.path, 'rb') as f:
                    file_data = f.read()
            elif media.data:
                file_data = media.data
            elif media.url:
                response = await session.get(media.url)
                file_data = response.content
            else:
                return None
            
            files = {'file': file_data}
            upload_data = {'description': media.alt_text} if media.alt_text else {}
            
            response = await session.post(
                f"{self.instance_url}/api/v1/media",
                headers=headers,
                files=files,
                data=upload_data
            )
            
            if response.status_code in [200, 201]:
                return response.json().get('id')
            return None
            
        except Exception as e:
            logger.error("Mastodon media upload failed", error=str(e))
            return None
    
    def _get_health_endpoint(self) -> str:
        return f"{self.instance_url}/api/v1/instance"


class ThreadsPoster(PlatformPoster):
    """Threads (Meta) poster"""
    
    def __init__(self, access_token: Optional[str] = None, user_id: Optional[str] = None):
        super().__init__()
        self.access_token = access_token or get_api_key('threads_access_token')
        self.user_id = user_id or config.get('threads', {}).get('user_id')
        self.base_url = "https://graph.threads.net/v1.0"
    
    @property
    def platform_type(self) -> PlatformType:
        return PlatformType.THREADS
    
    @property
    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            max_text_length=500,
            supports_images=True,
            supports_videos=True,
            supports_links=True,
            supports_polls=False,
            supports_threads=True,
            max_images=10,
            max_video_duration_seconds=300,
            supports_scheduling=False,
            supports_analytics=True
        )
    
    async def authenticate(self) -> bool:
        """Verify credentials"""
        if not self.access_token or not self.user_id:
            return False
        
        try:
            session = await self.get_session()
            response = await session.get(
                f"{self.base_url}/{self.user_id}",
                params={'access_token': self.access_token}
            )
            self._authenticated = response.status_code == 200
            return self._authenticated
        except Exception as e:
            logger.error("Threads authentication failed", error=str(e))
            return False
    
    @monitor_performance("threads_post")
    @retry_on_failure(max_retries=3, delay=1.0)
    async def post(self, content: PostContent) -> PostResult:
        """
        Post to Threads (two-step process: create container, then publish)
        """
        if not self._authenticated:
            if not await self.authenticate():
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error="Authentication failed"
                )
        
        # Validate content
        valid, error_msg = self._validate_content(content)
        if not valid:
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=error_msg
            )
        
        try:
            session = await self.get_session()
            
            # Step 1: Create media container if media provided
            media_container_id = None
            if content.media:
                media_container_id = await self._create_media_container(content.media[0])
                if not media_container_id:
                    return PostResult(
                        success=False,
                        platform=self.platform_type.value,
                        error="Failed to create media container"
                    )
            
            # Step 2: Create thread container
            container_data = {
                'user_id': self.user_id,
                'text': content.text,
                'access_token': self.access_token
            }
            
            if media_container_id:
                container_data['media_type'] = 'IMAGE' if content.media[0].type == 'image' else 'VIDEO'
                container_data['media_url'] = await self._get_media_url(content.media[0])
            
            if content.link_url:
                container_data['text'] += f"\n\n{content.link_url}"
            
            # Create container
            create_response = await session.post(
                f"{self.base_url}/{self.user_id}/threads",
                json=container_data
            )
            
            if create_response.status_code != 200:
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error=f"Failed to create thread container: HTTP {create_response.status_code}"
                )
            
            container_id = create_response.json().get('id')
            
            # Step 3: Publish the thread
            publish_response = await session.post(
                f"{self.base_url}/{self.user_id}/threads_publish",
                json={
                    'creation_id': container_id,
                    'access_token': self.access_token
                }
            )
            
            if publish_response.status_code == 200:
                result = publish_response.json()
                return PostResult(
                    success=True,
                    platform=self.platform_type.value,
                    post_id=result.get('id'),
                    url=f"https://threads.net/t/{result.get('id')}",
                    platform_response=result
                )
            else:
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error=f"Failed to publish thread: HTTP {publish_response.status_code}"
                )
        
        except Exception as e:
            logger.error("Threads post failed", error=str(e))
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=str(e)
            )
    
    async def _create_media_container(self, media: MediaAttachment) -> Optional[str]:
        """Create media container for Threads"""
        try:
            session = await self.get_session()
            media_url = await self._get_media_url(media)
            
            response = await session.post(
                f"{self.base_url}/{self.user_id}/threads",
                json={
                    'user_id': self.user_id,
                    'media_type': 'IMAGE' if media.type == 'image' else 'VIDEO',
                    'media_url': media_url,
                    'access_token': self.access_token
                }
            )
            
            if response.status_code == 200:
                return response.json().get('id')
            return None
            
        except Exception as e:
            logger.error("Threads media container creation failed", error=str(e))
            return None
    
    async def _get_media_url(self, media: MediaAttachment) -> str:
        """Get publicly accessible media URL"""
        if media.url:
            return media.url
        
        # For local files, would need to upload to a public server
        # This is a limitation - in production, use a CDN or cloud storage
        raise ProcessingError(
            "Threads requires publicly accessible media URLs. "
            "Upload media to a CDN or cloud storage first."
        )
    
    def _get_health_endpoint(self) -> str:
        return f"{self.base_url}/{self.user_id}"


class LinkedInPoster(PlatformPoster):
    """LinkedIn poster"""
    
    def __init__(self, access_token: Optional[str] = None):
        super().__init__()
        self.access_token = access_token or get_api_key('linkedin_access_token')
        self.base_url = "https://api.linkedin.com/v2"
        self._user_id: Optional[str] = None
    
    @property
    def platform_type(self) -> PlatformType:
        return PlatformType.LINKEDIN
    
    @property
    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            max_text_length=3000,
            supports_images=True,
            supports_videos=True,
            supports_links=True,
            supports_polls=True,
            supports_threads=False,
            max_images=9,
            max_video_duration_seconds=600,
            requires_title=False,
            supports_scheduling=True,
            supports_analytics=True
        )
    
    async def authenticate(self) -> bool:
        """Verify credentials and get user ID"""
        if not self.access_token:
            return False
        
        try:
            session = await self.get_session()
            response = await session.get(
                f"{self.base_url}/me",
                headers={"Authorization": f"Bearer {self.access_token}"}
            )
            
            if response.status_code == 200:
                data = response.json()
                self._user_id = data.get('id')
                self._authenticated = True
                return True
            return False
            
        except Exception as e:
            logger.error("LinkedIn authentication failed", error=str(e))
            return False
    
    @monitor_performance("linkedin_post")
    @retry_on_failure(max_retries=3, delay=1.0)
    async def post(self, content: PostContent) -> PostResult:
        """Post to LinkedIn"""
        if not self._authenticated:
            if not await self.authenticate():
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error="Authentication failed"
                )
        
        # Validate content
        valid, error_msg = self._validate_content(content)
        if not valid:
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=error_msg
            )
        
        try:
            session = await self.get_session()
            
            # Build post content
            post_data = {
                "author": f"urn:li:person:{self._user_id}",
                "lifecycleState": "PUBLISHED",
                "specificContent": {
                    "com.linkedin.ugc.ShareContent": {
                        "shareCommentary": {
                            "text": content.text
                        },
                        "shareMediaCategory": "NONE"
                    }
                },
                "visibility": {
                    "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
                }
            }
            
            # Add media if provided
            if content.media:
                media_ids = []
                for media in content.media:
                    media_id = await self._upload_media(media)
                    if media_id:
                        media_ids.append(media_id)
                
                if media_ids:
                    post_data["specificContent"]["com.linkedin.ugc.ShareContent"]["shareMediaCategory"] = "IMAGE"
                    post_data["specificContent"]["com.linkedin.ugc.ShareContent"]["media"] = [
                        {"media": media_id} for media_id in media_ids
                    ]
            
            # Add link if provided
            if content.link_url:
                post_data["specificContent"]["com.linkedin.ugc.ShareContent"]["shareMediaCategory"] = "ARTICLE"
                post_data["specificContent"]["com.linkedin.ugc.ShareContent"]["media"] = [
                    {
                        "status": "READY",
                        "description": {
                            "text": content.text
                        },
                        "originalUrl": content.link_url,
                        "title": {
                            "text": content.title or "Shared via delPHI"
                        }
                    }
                ]
            
            # Post to LinkedIn
            response = await session.post(
                f"{self.base_url}/ugcPosts",
                headers={
                    "Authorization": f"Bearer {self.access_token}",
                    "X-Restli-Protocol-Version": "2.0.0",
                    "Content-Type": "application/json"
                },
                json=post_data
            )
            
            if response.status_code == 201:
                result = response.json()
                post_id = result.get('id', '').split(':')[-1]
                return PostResult(
                    success=True,
                    platform=self.platform_type.value,
                    post_id=post_id,
                    url=f"https://linkedin.com/posts/{post_id}",
                    platform_response=result
                )
            else:
                error_data = response.json() if response.text else {}
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error=f"HTTP {response.status_code}: {error_data.get('message', 'Unknown error')}"
                )
        
        except Exception as e:
            logger.error("LinkedIn post failed", error=str(e))
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=str(e)
            )
    
    async def _upload_media(self, media: MediaAttachment) -> Optional[str]:
        """Upload media to LinkedIn"""
        # LinkedIn media upload is complex - requires multipart upload
        # Simplified version here - in production, implement full upload flow
        logger.warning("LinkedIn media upload requires full implementation")
        return None
    
    def _get_health_endpoint(self) -> str:
        return f"{self.base_url}/me"


class RedditPoster(PlatformPoster):
    """Reddit poster using official API"""
    
    def __init__(
        self,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        user_agent: str = "delPHI-Oracle/5.0"
    ):
        super().__init__()
        self.client_id = client_id or get_api_key('reddit_client_id')
        self.client_secret = client_secret or get_api_key('reddit_client_secret')
        self.username = username or config.get('reddit', {}).get('username')
        self.password = password or get_api_key('reddit_password')
        self.user_agent = user_agent
        self._access_token: Optional[str] = None
        self._token_expires_at: Optional[datetime] = None
    
    @property
    def platform_type(self) -> PlatformType:
        return PlatformType.REDDIT
    
    @property
    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            max_text_length=40000,
            supports_images=True,
            supports_videos=True,
            supports_links=True,
            supports_polls=True,
            supports_threads=False,
            max_images=20,
            max_video_duration_seconds=900,
            requires_title=True,
            supports_scheduling=False,
            supports_analytics=False
        )
    
    async def authenticate(self) -> bool:
        """Authenticate with Reddit OAuth2"""
        if not all([self.client_id, self.client_secret, self.username, self.password]):
            logger.warning("Reddit credentials not fully configured")
            return False
        
        # Check if token is still valid
        if self._access_token and self._token_expires_at:
            if datetime.utcnow() < (self._token_expires_at - timedelta(minutes=5)):
                return True
        
        try:
            session = await self.get_session()
            
            # Get access token
            response = await session.post(
                "https://www.reddit.com/api/v1/access_token",
                data={
                    'grant_type': 'password',
                    'username': self.username,
                    'password': self.password
                },
                auth=(self.client_id, self.client_secret),
                headers={'User-Agent': self.user_agent}
            )
            
            if response.status_code == 200:
                data = response.json()
                self._access_token = data['access_token']
                self._token_expires_at = datetime.utcnow() + timedelta(seconds=data['expires_in'])
                self._authenticated = True
                logger.info("Reddit authentication successful")
                return True
            else:
                logger.error("Reddit authentication failed", status=response.status_code)
                return False
                
        except Exception as e:
            logger.error("Reddit authentication failed", error=str(e))
            return False
    
    @monitor_performance("reddit_post")
    @retry_on_failure(max_retries=3, delay=1.0)
    async def post(self, content: PostContent) -> PostResult:
        """Post to Reddit (submit to subreddit)"""
        if not self._authenticated:
            if not await self.authenticate():
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error="Authentication failed"
                )
        
        # Validate content
        valid, error_msg = self._validate_content(content)
        if not valid:
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=error_msg
            )
        
        # Reddit requires a subreddit
        subreddit = content.metadata.get('subreddit')
        if not subreddit:
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error="Subreddit is required for Reddit posts"
            )
        
        # Reddit requires a title
        title = content.title or "Shared via delPHI"
        
        try:
            session = await self.get_session()
            headers = {
                'Authorization': f'Bearer {self._access_token}',
                'User-Agent': self.user_agent
            }
            
            # Determine post type and prepare data
            if content.link_url:
                # Link post
                post_data = {
                    'sr': subreddit,
                    'title': title,
                    'url': content.link_url,
                    'kind': 'link',
                    'resubmit': False
                }
            elif content.media and content.media[0].type == 'image':
                # Image post
                post_data = {
                    'sr': subreddit,
                    'title': title,
                    'text': content.text,
                    'kind': 'image',
                    'url': await self._get_media_url(content.media[0])
                }
            else:
                # Text post (self post)
                post_data = {
                    'sr': subreddit,
                    'title': title,
                    'text': content.text,
                    'kind': 'self',
                    'resubmit': False
                }
            
            # Submit post
            response = await session.post(
                "https://oauth.reddit.com/api/submit",
                headers=headers,
                data=post_data
            )
            
            if response.status_code == 200:
                result = response.json()
                if 'json' in result:
                    post_data = result['json']
                    if 'errors' in post_data and post_data['errors']:
                        return PostResult(
                            success=False,
                            platform=self.platform_type.value,
                            error=str(post_data['errors'])
                        )
                    
                    post_id = post_data.get('data', {}).get('id')
                    post_url = post_data.get('data', {}).get('url')
                    
                    return PostResult(
                        success=True,
                        platform=self.platform_type.value,
                        post_id=post_id,
                        url=post_url,
                        platform_response=result
                    )
            
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=f"HTTP {response.status_code}"
            )
        
        except Exception as e:
            logger.error("Reddit post failed", error=str(e))
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=str(e)
            )
    
    async def _get_media_url(self, media: MediaAttachment) -> str:
        """Get publicly accessible media URL"""
        if media.url:
            return media.url
        raise ProcessingError(
            "Reddit requires publicly accessible media URLs"
        )
    
    def _get_health_endpoint(self) -> str:
        return "https://oauth.reddit.com/api/v1/me"


class DiscordPoster(PlatformPoster):
    """Discord bot poster"""
    
    def __init__(self, bot_token: Optional[str] = None):
        super().__init__()
        self.bot_token = bot_token or get_api_key('discord_bot_token')
        self.base_url = "https://discord.com/api/v10"
    
    @property
    def platform_type(self) -> PlatformType:
        return PlatformType.DISCORD
    
    @property
    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            max_text_length=2000,
            supports_images=True,
            supports_videos=True,
            supports_links=True,
            supports_polls=False,
            supports_threads=False,
            max_images=10,
            max_video_duration_seconds=0,
            supports_scheduling=False,
            supports_analytics=False
        )
    
    async def authenticate(self) -> bool:
        """Verify bot token"""
        if not self.bot_token:
            return False
        
        try:
            session = await self.get_session()
            response = await session.get(
                f"{self.base_url}/users/@me",
                headers={"Authorization": f"Bot {self.bot_token}"}
            )
            self._authenticated = response.status_code == 200
            return self._authenticated
        except Exception as e:
            logger.error("Discord authentication failed", error=str(e))
            return False
    
    @monitor_performance("discord_post")
    @retry_on_failure(max_retries=3, delay=1.0)
    async def post(self, content: PostContent) -> PostResult:
        """Post to Discord channel"""
        if not self._authenticated:
            if not await self.authenticate():
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error="Authentication failed"
                )
        
        # Discord requires channel ID
        channel_id = content.metadata.get('channel_id')
        if not channel_id:
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error="Channel ID is required for Discord posts"
            )
        
        try:
            session = await self.get_session()
            headers = {"Authorization": f"Bot {self.bot_token}"}
            
            # Build message data
            message_data = {"content": content.text}
            
            # Add embed for links
            if content.link_url:
                message_data["content"] += f"\n\n{content.link_url}"
                message_data["embeds"] = [{
                    "url": content.link_url,
                    "title": content.title or "Shared via delPHI",
                    "description": content.text[:500] if len(content.text) > 500 else content.text
                }]
            
            # Handle media attachments
            files = []
            if content.media:
                for i, media in enumerate(content.media[:10]):  # Discord limit: 10 files
                    if media.path:
                        with open(media.path, 'rb') as f:
                            files.append(('file', (f'file_{i}', f.read())))
                    elif media.data:
                        files.append(('file', (f'file_{i}', media.data)))
                
                if files:
                    response = await session.post(
                        f"{self.base_url}/channels/{channel_id}/messages",
                        headers=headers,
                        data=message_data,
                        files=files
                    )
                else:
                    response = await session.post(
                        f"{self.base_url}/channels/{channel_id}/messages",
                        headers=headers,
                        json=message_data
                    )
            else:
                response = await session.post(
                    f"{self.base_url}/channels/{channel_id}/messages",
                    headers=headers,
                    json=message_data
                )
            
            if response.status_code == 200:
                result = response.json()
                return PostResult(
                    success=True,
                    platform=self.platform_type.value,
                    post_id=result.get('id'),
                    url=f"https://discord.com/channels/{result.get('guild_id')}/{channel_id}/{result.get('id')}",
                    platform_response=result
                )
            else:
                error_data = response.json() if response.text else {}
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error=f"HTTP {response.status_code}: {error_data.get('message', 'Unknown error')}"
                )
        
        except Exception as e:
            logger.error("Discord post failed", error=str(e))
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=str(e)
            )
    
    def _get_health_endpoint(self) -> str:
        return f"{self.base_url}/users/@me"


class UnifiedPlatformManager:
    """
    Manages multiple platform posters with a unified interface.
    
    Features:
    - Automatic platform detection
    - Unified posting interface
    - Platform capability checking
    - Batch posting to multiple platforms
    - Health monitoring
    """
    
    def __init__(self):
        self._posters: Dict[PlatformType, PlatformPoster] = {}
        self._initialize_posters()
    
    def _initialize_posters(self):
        """Initialize all available platform posters"""
        # Mastodon
        if get_api_key('mastodon_access_token'):
            self._posters[PlatformType.MASTODON] = MastodonPoster()
            logger.info("Mastodon poster initialized")
        
        # Bluesky (import from existing module)
        try:
            from ..ingestion.bluesky_client import bluesky_client
            self._posters[PlatformType.BLUESKY] = BlueskyAdapter(bluesky_client)
            logger.info("Bluesky poster initialized")
        except Exception as e:
            logger.debug("Bluesky not available", error=str(e))
        
        # Threads
        if get_api_key('threads_access_token'):
            self._posters[PlatformType.THREADS] = ThreadsPoster()
            logger.info("Threads poster initialized")
        
        # LinkedIn
        if get_api_key('linkedin_access_token'):
            self._posters[PlatformType.LINKEDIN] = LinkedInPoster()
            logger.info("LinkedIn poster initialized")
        
        # Reddit
        if get_api_key('reddit_client_id') and get_api_key('reddit_client_secret'):
            self._posters[PlatformType.REDDIT] = RedditPoster()
            logger.info("Reddit poster initialized")
        
        # Discord
        if get_api_key('discord_bot_token'):
            self._posters[PlatformType.DISCORD] = DiscordPoster()
            logger.info("Discord poster initialized")
        
        # Pixelfed (reuse Mastodon since API is compatible)
        if get_api_key('pixelfed_access_token'):
            self._posters[PlatformType.PIXELFED] = MastodonPoster(
                instance_url=config.get('pixelfed', {}).get('instance_url', 'https://pixelfed.social'),
                access_token=get_api_key('pixelfed_access_token')
            )
            logger.info("Pixelfed poster initialized")
        
        # Lemmy
        if get_api_key('lemmy_jwt'):
            self._posters[PlatformType.LEMMY] = LemmyAdapter()
            logger.info("Lemmy poster initialized")
    
    def get_poster(self, platform: PlatformType) -> Optional[PlatformPoster]:
        """Get poster for a specific platform"""
        return self._posters.get(platform)
    
    def get_available_platforms(self) -> List[PlatformType]:
        """Get list of available platforms"""
        return list(self._posters.keys())
    
    def get_capabilities(self, platform: PlatformType) -> Optional[PlatformCapabilities]:
        """Get capabilities for a platform"""
        poster = self.get_poster(platform)
        return poster.capabilities if poster else None
    
    async def post_to_platform(
        self,
        platform: PlatformType,
        content: PostContent
    ) -> PostResult:
        """Post to a specific platform"""
        poster = self.get_poster(platform)
        if not poster:
            return PostResult(
                success=False,
                platform=platform.value,
                error=f"Platform {platform.value} not configured"
            )
        
        return await poster.post(content)
    
    async def post_to_platforms(
        self,
        platforms: List[PlatformType],
        content: PostContent
    ) -> Dict[PlatformType, PostResult]:
        """Post to multiple platforms concurrently"""
        tasks = []
        platform_map = {}
        
        for platform in platforms:
            poster = self.get_poster(platform)
            if poster:
                tasks.append(poster.post(content))
                platform_map[len(tasks) - 1] = platform
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        formatted_results = {}
        for i, result in enumerate(results):
            platform = platform_map[i]
            if isinstance(result, Exception):
                formatted_results[platform] = PostResult(
                    success=False,
                    platform=platform.value,
                    error=str(result)
                )
            else:
                formatted_results[platform] = result
        
        return formatted_results
    
    async def post_to_all(
        self,
        content: PostContent,
        exclude_platforms: Optional[List[PlatformType]] = None
    ) -> Dict[PlatformType, PostResult]:
        """Post to all configured platforms"""
        exclude_platforms = exclude_platforms or []
        platforms = [p for p in self.get_available_platforms() if p not in exclude_platforms]
        return await self.post_to_platforms(platforms, content)
    
    async def health_check_all(self) -> Dict[PlatformType, bool]:
        """Check health of all platforms"""
        tasks = []
        platforms = []
        
        for platform, poster in self._posters.items():
            tasks.append(poster.health_check())
            platforms.append(platform)
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        return {
            platform: (result is True)
            for platform, result in zip(platforms, results)
        }
    
    async def close_all(self):
        """Close all platform connections"""
        for poster in self._posters.values():
            await poster.close()


class BlueskyAdapter(PlatformPoster):
    """Adapter to use existing Bluesky client with unified interface"""
    
    def __init__(self, bluesky_client):
        super().__init__()
        self.client = bluesky_client
    
    @property
    def platform_type(self) -> PlatformType:
        return PlatformType.BLUESKY
    
    @property
    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            max_text_length=300,
            supports_images=True,
            supports_videos=False,
            supports_links=True,
            supports_polls=False,
            supports_threads=False,
            max_images=4,
            supports_scheduling=False,
            supports_analytics=False
        )
    
    async def authenticate(self) -> bool:
        """Authenticate with Bluesky"""
        if hasattr(self.client, 'login'):
            return await self.client.login()
        return True
    
    async def post(self, content: PostContent) -> PostResult:
        """Post to Bluesky"""
        try:
            if hasattr(self.client, 'create_post'):
                result = await self.client.create_post(content.text)
                if result.get('success'):
                    return PostResult(
                        success=True,
                        platform=self.platform_type.value,
                        post_id=result.get('uri'),
                        url=f"https://bsky.app/profile/{self.client.identifier}/post/{result.get('uri', '').split('/')[-1]}",
                        platform_response=result
                    )
                else:
                    return PostResult(
                        success=False,
                        platform=self.platform_type.value,
                        error=result.get('error', 'Unknown error')
                    )
            else:
                return PostResult(
                    success=False,
                    platform=self.platform_type.value,
                    error="Bluesky client does not support posting"
                )
        except Exception as e:
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error=str(e)
            )
    
    def _get_health_endpoint(self) -> str:
        return "https://public.api.bsky.app/xrpc/com.atproto.server.describeServer"


class LemmyAdapter(PlatformPoster):
    """Adapter to use existing Lemmy integration with unified interface"""
    
    def __init__(self):
        super().__init__()
        from .platforms import lemmy
        self.client = lemmy
    
    @property
    def platform_type(self) -> PlatformType:
        return PlatformType.LEMMY
    
    @property
    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            max_text_length=10000,
            supports_images=True,
            supports_videos=True,
            supports_links=True,
            supports_polls=False,
            supports_threads=False,
            requires_title=True,
            supports_scheduling=False,
            supports_analytics=False
        )
    
    async def authenticate(self) -> bool:
        """Check if Lemmy is configured"""
        return bool(get_api_key('lemmy_jwt'))
    
    async def post(self, content: PostContent) -> PostResult:
        """Post to Lemmy community"""
        community_id = content.metadata.get('community_id')
        if not community_id:
            # Try to get community ID by name
            community_name = content.metadata.get('community_name')
            if community_name:
                community_id = await self.client.get_community_id(community_name)
        
        if not community_id:
            return PostResult(
                success=False,
                platform=self.platform_type.value,
                error="Lemmy community ID or name required"
            )
        
        title = content.title or "Shared via delPHI"
        
        result = await self.client.create_post(
            community_id=int(community_id),
            title=title,
            body=content.text,
            url=content.link_url
        )
        
        return PostResult(
            success=result.success,
            platform=self.platform_type.value,
            post_id=result.post_id,
            url=result.url,
            error=result.error
        )
    
    def _get_health_endpoint(self) -> str:
        instance_url = config.get('lemmy', {}).get('instance_url', 'https://lemmy.ml')
        return f"{instance_url}/api/v3/site"


# Global platform manager instance
platform_manager = UnifiedPlatformManager()


# Convenience functions
async def post_to_platform(
    platform: str,
    text: str,
    title: Optional[str] = None,
    media_paths: Optional[List[str]] = None,
    **kwargs
) -> PostResult:
    """Post to a specific platform"""
    platform_type = PlatformType(platform)
    
    media = []
    if media_paths:
        for path in media_paths:
            media.append(MediaAttachment(type='image', path=path))
    
    content = PostContent(
        text=text,
        title=title,
        media=media,
        metadata=kwargs
    )
    
    return await platform_manager.post_to_platform(platform_type, content)


async def post_to_platforms(
    platforms: List[str],
    text: str,
    title: Optional[str] = None,
    media_paths: Optional[List[str]] = None,
    **kwargs
) -> Dict[str, PostResult]:
    """Post to multiple platforms"""
    platform_types = [PlatformType(p) for p in platforms]
    
    media = []
    if media_paths:
        for path in media_paths:
            media.append(MediaAttachment(type='image', path=path))
    
    content = PostContent(
        text=text,
        title=title,
        media=media,
        metadata=kwargs
    )
    
    results = await platform_manager.post_to_platforms(platform_types, content)
    
    return {p.value: r for p, r in results.items()}


async def get_platform_capabilities(platform: str) -> Optional[Dict]:
    """Get capabilities for a platform"""
    caps = platform_manager.get_capabilities(PlatformType(platform))
    if caps:
        return {
            'max_text_length': caps.max_text_length,
            'supports_images': caps.supports_images,
            'supports_videos': caps.supports_videos,
            'supports_polls': caps.supports_polls,
            'max_images': caps.max_images
        }
    return None


# Initialize on module load
logger.info("Unified platform integration module loaded")
