"""
delPHI Oracle - Bluesky/AT Protocol Client
Integration with Bluesky Social via AT Protocol for decentralized social media access

AT Protocol Docs: https://atproto.com/
Bluesky API Docs: https://docs.bsky.app/
"""

import asyncio
from typing import List, Dict, Optional, Any
from datetime import datetime, timedelta
from dataclasses import dataclass, field
import re
import hashlib
import time

import httpx

from ..core.config import config, get_api_key
from ..core.logging import logger, monitor_performance, retry_with_backoff, ProcessingError


@dataclass
class BlueskyPost:
    """Represents a Bluesky post (record)"""
    uri: str
    cid: str
    text: str
    author: str
    author_did: str
    created_at: datetime
    reply_count: int
    repost_count: int
    like_count: int
    quote_count: int
    indexed_at: datetime
    raw_record: Dict = field(default_factory=dict)


@dataclass
class BlueskyProfile:
    """Represents a Bluesky profile"""
    did: str
    handle: str
    display_name: Optional[str]
    description: Optional[str]
    followers_count: int
    follows_count: int
    posts_count: int
    avatar_url: Optional[str]
    banner_url: Optional[str]
    created_at: Optional[datetime]
    raw_data: Dict = field(default_factory=dict)


class BlueskyClient:
    """
    Bluesky client using AT Protocol.
    
    Supports:
    - Unauthenticated access (public data only)
    - Authenticated access (posting, following, etc.)
    - Search, profile fetching, timeline
    - Automatic token refresh
    """
    
    def __init__(
        self,
        identifier: Optional[str] = None,
        password: Optional[str] = None,
        service_url: str = "https://bsky.social"
    ):
        self.service_url = service_url.rstrip('/')
        self.identifier = identifier or get_api_key("bluesky_identifier")
        self.password = password or get_api_key("bluesky_password")
        
        self._access_jwt: Optional[str] = None
        self._refresh_jwt: Optional[str] = None
        self._token_expires_at: Optional[datetime] = None
        self._did: Optional[str] = None
        
        self._session: Optional[httpx.AsyncClient] = None
        self._authenticated = False
        
        # Public API endpoint (no auth required)
        self.public_api = "https://public.api.bsky.app/xrpc"
        
    async def _get_session(self) -> httpx.AsyncClient:
        """Get or create HTTP session"""
        if not self._session or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=30.0,
                headers={
                    "User-Agent": "delPHI-Oracle/1.0 (Bluesky Client)",
                    "Accept": "application/json"
                }
            )
        return self._session
    
    @monitor_performance("bluesky_login")
    async def login(self) -> bool:
        """Authenticate with Bluesky"""
        if not self.identifier or not self.password:
            logger.warning("Bluesky credentials not configured")
            return False
        
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                # Create session to get access token
                response = await client.post(
                    f"{self.service_url}/xrpc/com.atproto.server.createSession",
                    json={
                        "identifier": self.identifier,
                        "password": self.password
                    }
                )
                
                if response.status_code != 200:
                    error_data = response.json()
                    raise ProcessingError(
                        f"Bluesky authentication failed: {error_data.get('error', 'Unknown error')}"
                    )
                
                data = response.json()
                self._access_jwt = data.get('accessJwt')
                self._refresh_jwt = data.get('refreshJwt')
                self._did = data.get('did')
                
                # Parse token expiration (JWT format: header.payload.signature)
                import base64
                import json
                try:
                    payload_b64 = self._access_jwt.split('.')[1]
                    # Add padding if needed
                    padding = 4 - len(payload_b64) % 4
                    if padding != 4:
                        payload_b64 += '=' * padding
                    payload = json.loads(base64.urlsafe_b64decode(payload_b64))
                    exp = payload.get('exp', 0)
                    self._token_expires_at = datetime.fromtimestamp(exp)
                except:
                    # Default to 1 hour if parsing fails
                    self._token_expires_at = datetime.utcnow() + timedelta(hours=1)
                
                self._authenticated = True
                logger.info("Bluesky authentication successful", 
                           handle=self.identifier,
                           did=self._did,
                           expires_at=self._token_expires_at)
                return True
                
        except Exception as e:
            logger.error("Bluesky login failed", error=str(e))
            return False
    
    async def ensure_authenticated(self) -> bool:
        """Ensure we have a valid access token"""
        if not self._authenticated:
            return await self.login()
        
        # Check if token is expiring soon (within 5 minutes)
        if self._token_expires_at and datetime.utcnow() >= (self._token_expires_at - timedelta(minutes=5)):
            logger.info("Refreshing Bluesky access token")
            await self.refresh_token()
        
        return self._authenticated
    
    async def refresh_token(self) -> bool:
        """Refresh access token using refresh JWT"""
        if not self._refresh_jwt:
            return await self.login()
        
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{self.service_url}/xrpc/com.atproto.server.refreshSession",
                    headers={"Authorization": f"Bearer {self._refresh_jwt}"}
                )
                
                if response.status_code != 200:
                    logger.warning("Token refresh failed, re-authenticating")
                    return await self.login()
                
                data = response.json()
                self._access_jwt = data.get('accessJwt')
                self._refresh_jwt = data.get('refreshJwt')
                
                # Parse new expiration
                import base64
                import json
                try:
                    payload_b64 = self._access_jwt.split('.')[1]
                    padding = 4 - len(payload_b64) % 4
                    if padding != 4:
                        payload_b64 += '=' * padding
                    payload = json.loads(base64.urlsafe_b64decode(payload_b64))
                    exp = payload.get('exp', 0)
                    self._token_expires_at = datetime.fromtimestamp(exp)
                except:
                    self._token_expires_at = datetime.utcnow() + timedelta(hours=1)
                
                logger.info("Bluesky token refreshed", expires_at=self._token_expires_at)
                return True
                
        except Exception as e:
            logger.error("Token refresh failed", error=str(e))
            return await self.login()
    
    def _get_auth_headers(self) -> Dict[str, str]:
        """Get authentication headers"""
        if self._access_jwt:
            return {"Authorization": f"Bearer {self._access_jwt}"}
        return {}
    
    @monitor_performance("bluesky_get_profile")
    @retry_with_backoff(max_attempts=3)
    async def get_profile(self, handle: str) -> Optional[BlueskyProfile]:
        """Get user profile by handle"""
        await self.ensure_authenticated()
        
        try:
            session = await self._get_session()
            response = await session.get(
                f"{self.public_api}/app.bsky.actor.getProfile",
                params={"actor": handle},
                headers=self._get_auth_headers()
            )
            
            if response.status_code == 404:
                return None
            
            if response.status_code != 200:
                raise ProcessingError(f"Bluesky API error: {response.status_code}")
            
            data = response.json()
            
            profile = BlueskyProfile(
                did=data.get('did', ''),
                handle=data.get('handle', ''),
                display_name=data.get('displayName'),
                description=data.get('description'),
                followers_count=data.get('followersCount', 0),
                follows_count=data.get('followsCount', 0),
                posts_count=data.get('postsCount', 0),
                avatar_url=data.get('avatar'),
                banner_url=data.get('banner'),
                created_at=datetime.fromisoformat(data['createdAt'].replace('Z', '+00:00')) if data.get('createdAt') else None,
                raw_data=data
            )
            
            logger.info("Bluesky profile fetched",
                       handle=handle,
                       followers=profile.followers_count,
                       posts=profile.posts_count)
            
            return profile
            
        except httpx.TimeoutException:
            raise ProcessingError("Bluesky API timeout")
        except Exception as e:
            raise ProcessingError(f"Bluesky profile fetch failed: {str(e)}")
    
    @monitor_performance("bluesky_get_posts")
    @retry_with_backoff(max_attempts=3)
    async def get_author_posts(self, handle: str, limit: int = 20) -> List[BlueskyPost]:
        """Get posts from an author"""
        await self.ensure_authenticated()
        
        try:
            session = await self._get_session()
            response = await session.get(
                f"{self.public_api}/app.bsky.feed.getAuthorFeed",
                params={
                    "actor": handle,
                    "limit": min(limit, 100)  # Max 100 per request
                },
                headers=self._get_auth_headers()
            )
            
            if response.status_code != 200:
                raise ProcessingError(f"Bluesky API error: {response.status_code}")
            
            data = response.json()
            feed = data.get('feed', [])
            
            posts = []
            for item in feed[:limit]:
                post = self._parse_feed_item(item)
                if post:
                    posts.append(post)
            
            logger.info("Bluesky author posts fetched",
                       handle=handle,
                       post_count=len(posts))
            
            return posts
            
        except Exception as e:
            raise ProcessingError(f"Bluesky posts fetch failed: {str(e)}")
    
    def _parse_feed_item(self, item: Dict) -> Optional[BlueskyPost]:
        """Parse a feed item into BlueskyPost"""
        try:
            record = item.get('post', {})
            record_data = record.get('record', {})
            
            # Parse timestamp
            created_at = None
            if record_data.get('createdAt'):
                try:
                    created_at = datetime.fromisoformat(
                        record_data['createdAt'].replace('Z', '+00:00')
                    )
                except:
                    pass
            
            indexed_at = None
            if record.get('indexedAt'):
                try:
                    indexed_at = datetime.fromisoformat(
                        record['indexedAt'].replace('Z', '+00:00')
                    )
                except:
                    pass
            
            return BlueskyPost(
                uri=record.get('uri', ''),
                cid=record.get('cid', ''),
                text=record_data.get('text', ''),
                author=record.get('author', {}).get('handle', ''),
                author_did=record.get('author', {}).get('did', ''),
                created_at=created_at or datetime.utcnow(),
                reply_count=record.get('replyCount', 0),
                repost_count=record.get('repostCount', 0),
                like_count=record.get('likeCount', 0),
                quote_count=record.get('quoteCount', 0),
                indexed_at=indexed_at or datetime.utcnow(),
                raw_record=record
            )
        except Exception as e:
            logger.warning("Failed to parse Bluesky feed item", error=str(e))
            return None
    
    @monitor_performance("bluesky_search")
    @retry_with_backoff(max_attempts=3)
    async def search_posts(self, query: str, limit: int = 20) -> List[BlueskyPost]:
        """Search posts by keyword"""
        await self.ensure_authenticated()
        
        try:
            session = await self._get_session()
            response = await session.get(
                f"{self.public_api}/app.bsky.feed.searchPosts",
                params={
                    "q": query,
                    "limit": min(limit, 100)
                },
                headers=self._get_auth_headers()
            )
            
            if response.status_code != 200:
                raise ProcessingError(f"Bluesky API error: {response.status_code}")
            
            data = response.json()
            feed = data.get('posts', [])
            
            posts = []
            for record in feed[:limit]:
                post = self._parse_search_result(record)
                if post:
                    posts.append(post)
            
            logger.info("Bluesky search completed",
                       query=query,
                       post_count=len(posts))
            
            return posts
            
        except Exception as e:
            raise ProcessingError(f"Bluesky search failed: {str(e)}")
    
    def _parse_search_result(self, record: Dict) -> Optional[BlueskyPost]:
        """Parse search result into BlueskyPost"""
        try:
            created_at = None
            if record.get('createdAt'):
                try:
                    created_at = datetime.fromisoformat(
                        record['createdAt'].replace('Z', '+00:00')
                    )
                except:
                    pass
            
            return BlueskyPost(
                uri=record.get('uri', ''),
                cid=record.get('cid', ''),
                text=record.get('record', {}).get('text', ''),
                author=record.get('author', {}).get('handle', ''),
                author_did=record.get('author', {}).get('did', ''),
                created_at=created_at or datetime.utcnow(),
                reply_count=record.get('replyCount', 0),
                repost_count=record.get('repostCount', 0),
                like_count=record.get('likeCount', 0),
                quote_count=record.get('quoteCount', 0),
                indexed_at=datetime.utcnow(),
                raw_record=record
            )
        except Exception as e:
            logger.warning("Failed to parse Bluesky search result", error=str(e))
            return None
    
    @monitor_performance("bluesky_post")
    async def create_post(self, text: str, media_uris: Optional[List[str]] = None) -> Dict:
        """Create a new post on Bluesky"""
        if not self._authenticated:
            raise ProcessingError("Must be authenticated to post")
        
        try:
            session = await self._get_session()
            
            # Prepare record
            record = {
                "$type": "app.bsky.feed.post",
                "text": text,
                "createdAt": datetime.utcnow().isoformat()
            }
            
            # Add facets for mentions and hashtags
            facets = []
            
            # Find mentions (@username)
            for match in re.finditer(r'@(\w+)', text):
                facets.append({
                    "index": {
                        "byteStart": match.start(),
                        "byteEnd": match.end()
                    },
                    "features": [{
                        "$type": "app.bsky.richtext.facet#mention",
                        "did": f"did:web:{match.group(1)}.bsky.social"
                    }]
                })
            
            # Find hashtags
            for match in re.finditer(r'#(\w+)', text):
                facets.append({
                    "index": {
                        "byteStart": match.start(),
                        "byteEnd": match.end()
                    },
                    "features": [{
                        "$type": "app.bsky.richtext.facet#tag",
                        "tag": match.group(1)
                    }]
                })
            
            if facets:
                record["facets"] = facets
            
            # Upload media if provided
            if media_uris:
                embeds = []
                for uri in media_uris:
                    embed = await self._upload_media(uri)
                    if embed:
                        embeds.append(embed)
                
                if embeds:
                    record["embed"] = {
                        "$type": "app.bsky.embed.images",
                        "images": embeds
                    }
            
            # Create post
            response = await session.post(
                f"{self.service_url}/xrpc/com.atproto.repo.createRecord",
                headers=self._get_auth_headers(),
                json={
                    "repo": self._did,
                    "collection": "app.bsky.feed.post",
                    "record": record
                }
            )
            
            if response.status_code != 200:
                error_data = response.json()
                raise ProcessingError(f"Bluesky post failed: {error_data.get('error', 'Unknown error')}")
            
            data = response.json()
            
            logger.info("Bluesky post created",
                       uri=data.get('uri'),
                       cid=data.get('cid'))
            
            return {
                "success": True,
                "uri": data.get('uri'),
                "cid": data.get('cid'),
                "post_url": f"https://bsky.app/profile/{self.identifier}/post/{data['uri'].split('/')[-1]}"
            }
            
        except Exception as e:
            logger.error("Bluesky post creation failed", error=str(e))
            return {
                "success": False,
                "error": str(e)
            }
    
    async def _upload_media(self, media_uri: str) -> Optional[Dict]:
        """Upload media for embedding in post"""
        try:
            session = await self._get_session()
            
            # Read and upload image
            with open(media_uri, 'rb') as f:
                image_data = f.read()
            
            # Determine MIME type
            import mimetypes
            mime_type = mimetypes.guess_type(media_uri)[0] or 'image/jpeg'
            
            # Upload to blob server
            upload_response = await session.post(
                f"{self.service_url}/xrpc/com.atproto.repo.uploadBlob",
                headers={
                    **self._get_auth_headers(),
                    "Content-Type": mime_type
                },
                content=image_data
            )
            
            if upload_response.status_code != 200:
                logger.warning("Media upload failed", uri=media_uri)
                return None
            
            blob_data = upload_response.json()
            
            return {
                "image": blob_data.get('blob'),
                "alt": "Image"  # Should be provided by user
            }
            
        except Exception as e:
            logger.error("Media upload failed", error=str(e))
            return None
    
    @monitor_performance("bluesky_get_likes")
    async def get_post_likes(self, post_uri: str, limit: int = 50) -> List[Dict]:
        """Get likes for a post"""
        await self.ensure_authenticated()
        
        try:
            session = await self._get_session()
            response = await session.get(
                f"{self.public_api}/app.bsky.feed.getLikes",
                params={
                    "uri": post_uri,
                    "limit": min(limit, 100)
                },
                headers=self._get_auth_headers()
            )
            
            if response.status_code != 200:
                return []
            
            data = response.json()
            return data.get('likes', [])
            
        except Exception as e:
            logger.error("Failed to get post likes", error=str(e))
            return []
    
    @monitor_performance("bluesky_get_reposts")
    async def get_post_reposts(self, post_uri: str, limit: int = 50) -> List[Dict]:
        """Get reposts for a post"""
        await self.ensure_authenticated()
        
        try:
            session = await self._get_session()
            response = await session.get(
                f"{self.public_api}/app.bsky.feed.getRepostedBy",
                params={
                    "uri": post_uri,
                    "limit": min(limit, 100)
                },
                headers=self._get_auth_headers()
            )
            
            if response.status_code != 200:
                return []
            
            data = response.json()
            return data.get('repostedBy', [])
            
        except Exception as e:
            logger.error("Failed to get post reposts", error=str(e))
            return []
    
    async def follow(self, handle: str) -> bool:
        """Follow a user"""
        if not self._authenticated:
            raise ProcessingError("Must be authenticated to follow")
        
        try:
            # Get user's DID
            profile = await self.get_profile(handle)
            if not profile:
                return False
            
            session = await self._get_session()
            response = await session.post(
                f"{self.service_url}/xrpc/com.atproto.repo.createRecord",
                headers=self._get_auth_headers(),
                json={
                    "repo": self._did,
                    "collection": "app.bsky.graph.follow",
                    "record": {
                        "$type": "app.bsky.graph.follow",
                        "subject": profile.did,
                        "createdAt": datetime.utcnow().isoformat()
                    }
                }
            )
            
            return response.status_code == 200
            
        except Exception as e:
            logger.error("Follow failed", error=str(e))
            return False
    
    async def like_post(self, post_uri: str) -> bool:
        """Like a post"""
        if not self._authenticated:
            raise ProcessingError("Must be authenticated to like")
        
        try:
            session = await self._get_session()
            response = await session.post(
                f"{self.service_url}/xrpc/com.atproto.repo.createRecord",
                headers=self._get_auth_headers(),
                json={
                    "repo": self._did,
                    "collection": "app.bsky.feed.like",
                    "record": {
                        "$type": "app.bsky.feed.like",
                        "subject": post_uri,
                        "createdAt": datetime.utcnow().isoformat()
                    }
                }
            )
            
            return response.status_code == 200
            
        except Exception as e:
            logger.error("Like failed", error=str(e))
            return False
    
    async def repost(self, post_uri: str) -> bool:
        """Repost a post"""
        if not self._authenticated:
            raise ProcessingError("Must be authenticated to repost")
        
        try:
            session = await self._get_session()
            response = await session.post(
                f"{self.service_url}/xrpc/com.atproto.repo.createRecord",
                headers=self._get_auth_headers(),
                json={
                    "repo": self._did,
                    "collection": "app.bsky.feed.repost",
                    "record": {
                        "$type": "app.bsky.feed.repost",
                        "subject": post_uri,
                        "createdAt": datetime.utcnow().isoformat()
                    }
                }
            )
            
            return response.status_code == 200
            
        except Exception as e:
            logger.error("Repost failed", error=str(e))
            return False
    
    async def close(self):
        """Clean up resources"""
        if self._session:
            await self._session.aclose()
        logger.info("Bluesky client closed")


# Convert BlueskyPost to standard format for delPHI
def bluesky_to_standard(post: BlueskyPost) -> Dict[str, Any]:
    """Convert BlueskyPost to standard delPHI post format"""
    return {
        'id': post.uri.split('/')[-1],
        'source': 'bluesky',
        'source_url': f"https://bsky.app/profile/{post.author}/post/{post.uri.split('/')[-1]}",
        'text': post.text,
        'author': post.author,
        'author_did': post.author_did,
        'timestamp': post.created_at.isoformat(),
        'likes': post.like_count,
        'retweets': post.repost_count,
        'replies': post.reply_count,
        'quotes': post.quote_count,
        'raw': post.raw_record
    }


# Convert BlueskyProfile to standard format
def bluesky_profile_to_standard(profile: BlueskyProfile) -> Dict[str, Any]:
    """Convert BlueskyProfile to standard delPHI profile format"""
    return {
        'username': profile.handle,
        'source': 'bluesky',
        'did': profile.did,
        'display_name': profile.display_name,
        'bio': profile.description,
        'followers_count': profile.followers_count,
        'following_count': profile.follows_count,
        'posts_count': profile.posts_count,
        'avatar_url': profile.avatar_url,
        'banner_url': profile.banner_url,
        'verified': False,  # Bluesky doesn't have verification in traditional sense
        'created_at': profile.created_at.isoformat() if profile.created_at else None,
        'raw': profile.raw_data
    }


# Global client instance
bluesky_client = BlueskyClient()


# Convenience functions for use in other modules
async def get_bluesky_posts(handle: str, limit: int = 20) -> List[Dict]:
    """Get posts from a Bluesky user"""
    posts = await bluesky_client.get_author_posts(handle, limit)
    return [bluesky_to_standard(p) for p in posts]


async def get_bluesky_profile(handle: str) -> Optional[Dict]:
    """Get Bluesky profile"""
    profile = await bluesky_client.get_profile(handle)
    if profile:
        return bluesky_profile_to_standard(profile)
    return None


async def search_bluesky(query: str, limit: int = 20) -> List[Dict]:
    """Search Bluesky posts"""
    posts = await bluesky_client.search_posts(query, limit)
    return [bluesky_to_standard(p) for p in posts]


async def post_to_bluesky(text: str, media_uris: Optional[List[str]] = None) -> Dict:
    """Post to Bluesky"""
    return await bluesky_client.create_post(text, media_uris)
