"""
delPHI Oracle - Media Collector
Scrapes, stores, and manages media (images, videos) from social media profiles
"""

import asyncio
from typing import List, Dict, Optional, Any
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass
import hashlib
import json
import mimetypes

import httpx
from PIL import Image
import io

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.sqlite_manager import sqlite_manager


@dataclass
class MediaItem:
    """Represents a media item"""
    id: str
    url: str
    local_path: Optional[str]
    media_type: str  # 'image', 'video', 'gif'
    source_platform: str
    source_account: str
    source_post_id: Optional[str]
    width: Optional[int]
    height: Optional[int]
    file_size: Optional[int]
    mime_type: Optional[str]
    collected_at: datetime
    metadata: Dict[str, Any]


class MediaCollector:
    """Collects and manages media from social media sources"""
    
    def __init__(self, media_dir: Optional[Path] = None):
        self.media_dir = media_dir or Path(config.get('media_dir', 'media'))
        self.media_dir.mkdir(parents=True, exist_ok=True)
        
        # Create subdirectories
        (self.media_dir / 'images').mkdir(exist_ok=True)
        (self.media_dir / 'videos').mkdir(exist_ok=True)
        (self.media_dir / 'thumbnails').mkdir(exist_ok=True)
        
        self.db_table = "media_items"
        self._ensure_media_table()
    
    def _ensure_media_table(self):
        """Create media table if it doesn't exist"""
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.db_table} (
                id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                local_path TEXT,
                media_type TEXT NOT NULL,
                source_platform TEXT NOT NULL,
                source_account TEXT NOT NULL,
                source_post_id TEXT,
                width INTEGER,
                height INTEGER,
                file_size INTEGER,
                mime_type TEXT,
                collected_at TEXT NOT NULL,
                metadata TEXT,
                UNIQUE(url, source_account)
            )
        """)
        
        # Create indexes
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_media_account ON {self.db_table}(source_account)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_media_type ON {self.db_table}(media_type)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_media_collected ON {self.db_table}(collected_at)"
        )
    
    def _generate_media_id(self, url: str, account: str) -> str:
        """Generate unique ID for media item"""
        key = f"{url}|{account}"
        return hashlib.sha256(key.encode()).hexdigest()[:16]
    
    def _get_media_path(self, media_id: str, media_type: str, extension: str) -> Path:
        """Get local path for media file"""
        subdir = 'images' if media_type == 'image' else 'videos'
        return self.media_dir / subdir / f"{media_id}{extension}"
    
    @monitor_performance("download_media")
    async def download_media(self, url: str, timeout: int = 30) -> Optional[bytes]:
        """Download media from URL"""
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                response = await client.get(url)
                
                if response.status_code == 200:
                    return response.content
                else:
                    logger.warning("Media download failed", 
                                 url=url, 
                                 status_code=response.status_code)
                    return None
                    
        except Exception as e:
            logger.error("Media download error", url=url, error=str(e))
            return None
    
    def _analyze_image(self, image_data: bytes) -> Dict[str, Any]:
        """Analyze image properties"""
        try:
            image = Image.open(io.BytesIO(image_data))
            
            return {
                'width': image.width,
                'height': image.height,
                'format': image.format,
                'mode': image.mode,
                'file_size': len(image_data)
            }
        except Exception as e:
            logger.warning("Image analysis failed", error=str(e))
            return {}
    
    def _create_thumbnail(self, image_data: bytes, media_id: str, 
                         max_size: tuple = (300, 300)) -> Optional[Path]:
        """Create thumbnail for image"""
        try:
            image = Image.open(io.BytesIO(image_data))
            image.thumbnail(max_size, Image.Resampling.LANCZOS)
            
            thumbnail_path = self.media_dir / 'thumbnails' / f"{media_id}_thumb.jpg"
            image.save(thumbnail_path, 'JPEG', quality=85)
            
            return thumbnail_path
            
        except Exception as e:
            logger.warning("Thumbnail creation failed", error=str(e))
            return None
    
    @monitor_performance("collect_media_item")
    async def collect_media_item(self, url: str, source_account: str,
                                 source_platform: str = 'nitter',
                                 source_post_id: Optional[str] = None,
                                 download: bool = True) -> Optional[MediaItem]:
        """Collect a single media item"""
        
        media_id = self._generate_media_id(url, source_account)
        
        # Check if already collected
        existing = sqlite_manager.fetch_one(
            f"SELECT * FROM {self.db_table} WHERE id = ?",
            (media_id,)
        )
        
        if existing:
            logger.debug("Media already collected", media_id=media_id)
            return self._row_to_media_item(existing)
        
        # Determine media type from URL
        url_lower = url.lower()
        if any(ext in url_lower for ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp']):
            media_type = 'image'
        elif any(ext in url_lower for ext in ['.mp4', '.mov', '.webm']):
            media_type = 'video'
        else:
            media_type = 'image'  # Default assumption
        
        local_path = None
        width = None
        height = None
        file_size = None
        mime_type = None
        metadata = {}
        
        # Download if requested
        if download:
            media_data = await self.download_media(url)
            
            if media_data:
                # Determine extension
                mime_type = mimetypes.guess_type(url)[0]
                extension = mimetypes.guess_extension(mime_type) if mime_type else '.jpg'
                
                # Save to disk
                local_path = self._get_media_path(media_id, media_type, extension)
                local_path.write_bytes(media_data)
                
                file_size = len(media_data)
                
                # Analyze if image
                if media_type == 'image':
                    analysis = self._analyze_image(media_data)
                    width = analysis.get('width')
                    height = analysis.get('height')
                    metadata['format'] = analysis.get('format')
                    metadata['mode'] = analysis.get('mode')
                    
                    # Create thumbnail
                    thumbnail_path = self._create_thumbnail(media_data, media_id)
                    if thumbnail_path:
                        metadata['thumbnail'] = str(thumbnail_path)
                
                logger.info("Media downloaded", 
                          media_id=media_id,
                          media_type=media_type,
                          file_size=file_size)
        
        # Store in database
        collected_at = datetime.utcnow()
        
        sqlite_manager.execute(f"""
            INSERT INTO {self.db_table}
            (id, url, local_path, media_type, source_platform, source_account,
             source_post_id, width, height, file_size, mime_type, collected_at, metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            media_id,
            url,
            str(local_path) if local_path else None,
            media_type,
            source_platform,
            source_account,
            source_post_id,
            width,
            height,
            file_size,
            mime_type,
            collected_at.isoformat(),
            json.dumps(metadata)
        ))
        
        media_item = MediaItem(
            id=media_id,
            url=url,
            local_path=str(local_path) if local_path else None,
            media_type=media_type,
            source_platform=source_platform,
            source_account=source_account,
            source_post_id=source_post_id,
            width=width,
            height=height,
            file_size=file_size,
            mime_type=mime_type,
            collected_at=collected_at,
            metadata=metadata
        )
        
        return media_item
    
    def _row_to_media_item(self, row: tuple) -> MediaItem:
        """Convert database row to MediaItem"""
        return MediaItem(
            id=row[0],
            url=row[1],
            local_path=row[2],
            media_type=row[3],
            source_platform=row[4],
            source_account=row[5],
            source_post_id=row[6],
            width=row[7],
            height=row[8],
            file_size=row[9],
            mime_type=row[10],
            collected_at=datetime.fromisoformat(row[11]),
            metadata=json.loads(row[12]) if row[12] else {}
        )
    
    @monitor_performance("collect_from_posts")
    async def collect_from_posts(self, posts: List[Dict[str, Any]], 
                                source_account: str,
                                source_platform: str = 'nitter',
                                download: bool = True) -> List[MediaItem]:
        """Collect media from a list of posts"""
        
        media_items = []
        
        for post in posts:
            # Extract media URLs from post
            media_urls = []
            
            # Check for media in post data
            if 'media' in post and isinstance(post['media'], list):
                for media in post['media']:
                    if isinstance(media, dict) and 'url' in media:
                        media_urls.append(media['url'])
                    elif isinstance(media, str):
                        media_urls.append(media)
            
            # Check for attachments
            if 'attachments' in post and isinstance(post['attachments'], list):
                for attachment in post['attachments']:
                    if isinstance(attachment, dict) and 'url' in attachment:
                        media_urls.append(attachment['url'])
            
            # Collect each media item
            for url in media_urls:
                try:
                    media_item = await self.collect_media_item(
                        url=url,
                        source_account=source_account,
                        source_platform=source_platform,
                        source_post_id=post.get('id'),
                        download=download
                    )
                    
                    if media_item:
                        media_items.append(media_item)
                        
                except Exception as e:
                    logger.error("Failed to collect media item", 
                               url=url, 
                               error=str(e))
        
        logger.info("Collected media from posts", 
                   post_count=len(posts),
                   media_count=len(media_items),
                   source_account=source_account)
        
        return media_items
    
    @monitor_performance("collect_from_profile")
    async def collect_from_profile(self, username: str, 
                                   source_platform: str = 'nitter',
                                   max_posts: int = 20,
                                   download: bool = True) -> List[MediaItem]:
        """Collect media from a user's profile"""
        
        from ..ingestion.source_manager import source_manager
        
        # Fetch user's posts
        posts = await source_manager.get_user_posts(username, count=max_posts)
        
        if not posts:
            logger.warning("No posts found for profile", username=username)
            return []
        
        # Collect media from posts
        media_items = await self.collect_from_posts(
            posts=posts,
            source_account=username,
            source_platform=source_platform,
            download=download
        )
        
        return media_items
    
    def get_media_by_account(self, account: str, 
                            media_type: Optional[str] = None,
                            limit: int = 50) -> List[MediaItem]:
        """Get media items for an account"""
        
        if media_type:
            query = f"""
                SELECT * FROM {self.db_table}
                WHERE source_account = ? AND media_type = ?
                ORDER BY collected_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (account, media_type, limit))
        else:
            query = f"""
                SELECT * FROM {self.db_table}
                WHERE source_account = ?
                ORDER BY collected_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (account, limit))
        
        return [self._row_to_media_item(row) for row in rows]
    
    def get_recent_media(self, media_type: Optional[str] = None,
                        limit: int = 50) -> List[MediaItem]:
        """Get recently collected media"""
        
        if media_type:
            query = f"""
                SELECT * FROM {self.db_table}
                WHERE media_type = ?
                ORDER BY collected_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (media_type, limit))
        else:
            query = f"""
                SELECT * FROM {self.db_table}
                ORDER BY collected_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (limit,))
        
        return [self._row_to_media_item(row) for row in rows]
    
    def get_media_stats(self, account: Optional[str] = None) -> Dict[str, Any]:
        """Get statistics about collected media"""
        
        if account:
            total = sqlite_manager.fetch_one(
                f"SELECT COUNT(*) FROM {self.db_table} WHERE source_account = ?",
                (account,)
            )[0]
            
            by_type = sqlite_manager.fetch_all(
                f"""SELECT media_type, COUNT(*) as count 
                   FROM {self.db_table} 
                   WHERE source_account = ?
                   GROUP BY media_type""",
                (account,)
            )
            
            total_size = sqlite_manager.fetch_one(
                f"SELECT SUM(file_size) FROM {self.db_table} WHERE source_account = ?",
                (account,)
            )[0] or 0
        else:
            total = sqlite_manager.fetch_one(
                f"SELECT COUNT(*) FROM {self.db_table}"
            )[0]
            
            by_type = sqlite_manager.fetch_all(
                f"""SELECT media_type, COUNT(*) as count 
                   FROM {self.db_table} 
                   GROUP BY media_type"""
            )
            
            total_size = sqlite_manager.fetch_one(
                f"SELECT SUM(file_size) FROM {self.db_table}"
            )[0] or 0
        
        return {
            'total_items': total,
            'by_type': {row[0]: row[1] for row in by_type},
            'total_size_bytes': total_size,
            'total_size_mb': round(total_size / (1024 * 1024), 2)
        }
    
    async def create_media_collection(self, account: str, 
                                     collection_name: str,
                                     media_type: str = 'image',
                                     limit: int = 10) -> Dict[str, Any]:
        """Create a curated collection of media"""
        
        media_items = self.get_media_by_account(account, media_type, limit)
        
        if not media_items:
            return {
                'success': False,
                'error': 'No media found for account'
            }
        
        collection = {
            'name': collection_name,
            'account': account,
            'media_type': media_type,
            'created_at': datetime.utcnow().isoformat(),
            'items': [
                {
                    'id': item.id,
                    'url': item.url,
                    'local_path': item.local_path,
                    'width': item.width,
                    'height': item.height,
                    'collected_at': item.collected_at.isoformat()
                }
                for item in media_items
            ]
        }
        
        # Save collection metadata
        collection_path = self.media_dir / f"collection_{account}_{collection_name}.json"
        collection_path.write_text(json.dumps(collection, indent=2))
        
        logger.info("Media collection created", 
                   collection_name=collection_name,
                   item_count=len(media_items))
        
        return {
            'success': True,
            'collection': collection,
            'collection_path': str(collection_path)
        }


# Utility functions
async def collect_profile_media(username: str, max_posts: int = 20) -> List[MediaItem]:
    """Quick function to collect media from a profile"""
    collector = MediaCollector()
    return await collector.collect_from_profile(username, max_posts=max_posts)


async def get_account_media_stats(username: str) -> Dict[str, Any]:
    """Quick function to get media stats for an account"""
    collector = MediaCollector()
    return collector.get_media_stats(username)


# Export instance
media_collector = MediaCollector()
