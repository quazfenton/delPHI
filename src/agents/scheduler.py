"""
delPHI Oracle - Content Scheduler
Manages scheduled content posting with calendar view and queue management
"""

import asyncio
from typing import List, Dict, Optional, Any
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from enum import Enum
import json
import hashlib
import uuid

from ..core.config import config
from ..core.logging import logger, monitor_performance
from ..storage.sqlite_manager import sqlite_manager
from ..synthesis.reworder import AdvancedReworder, RewordingRequest, ContentStyle, Platform
from ..core.production_utils import prod

# Import platform clients with error handling
try:
    from ..integrations.platforms import mastodon, pixelfed, lemmy
    PLATFORMS_AVAILABLE = True
except Exception as e:
    logger.warning("Platform imports failed - posting will be limited", error=str(e))
    PLATFORMS_AVAILABLE = False
    mastodon = None
    pixelfed = None
    lemmy = None

# Import Bluesky client
try:
    from ..ingestion.bluesky_client import bluesky_client
    BLUESKY_AVAILABLE = True
except Exception as e:
    logger.warning("Bluesky client import failed", error=str(e))
    BLUESKY_AVAILABLE = False
    bluesky_client = None


class PostStatus(Enum):
    """Status of scheduled post"""
    PENDING = "pending"
    PUBLISHING = "publishing"
    POSTED = "posted"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class ScheduledPost:
    """Represents a scheduled post"""
    id: str
    content: str
    platforms: List[str]
    scheduled_time: datetime
    status: PostStatus
    created_at: datetime
    created_by: Optional[str] = None
    posted_at: Optional[datetime] = None
    posted_ids: Dict[str, str] = field(default_factory=dict)
    error_message: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    style: Optional[str] = None
    original_content: Optional[str] = None


class ContentScheduler:
    """
    Manages scheduled content posting.
    
    Features:
    - Schedule posts for future publishing
    - Multi-platform posting
    - Queue management
    - Calendar view support
    - Automatic retry on failure
    - Post statistics
    """
    
    def __init__(self):
        self.table_name = "scheduled_posts"
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._ensure_table()
        logger.info("Content scheduler initialized")
    
    def _ensure_table(self):
        """Create scheduled posts table"""
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.table_name} (
                id TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                platforms TEXT NOT NULL,
                scheduled_time TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                created_by TEXT,
                posted_at TEXT,
                posted_ids TEXT,
                error_message TEXT,
                metadata TEXT,
                style TEXT,
                original_content TEXT
            )
        """)
        
        # Create indexes for performance
        sqlite_manager.execute(f"""
            CREATE INDEX IF NOT EXISTS idx_scheduled_time 
            ON {self.table_name} (scheduled_time)
        """)
        sqlite_manager.execute(f"""
            CREATE INDEX IF NOT EXISTS idx_status 
            ON {self.table_name} (status)
        """)
        
        logger.debug("Scheduled posts table initialized")
    
    def _to_dict(self, post: ScheduledPost) -> Dict:
        """Convert ScheduledPost to dict for database"""
        return {
            'id': post.id,
            'content': post.content,
            'platforms': json.dumps(post.platforms),
            'scheduled_time': post.scheduled_time.isoformat(),
            'status': post.status.value,
            'created_at': post.created_at.isoformat(),
            'created_by': post.created_by,
            'posted_at': post.posted_at.isoformat() if post.posted_at else None,
            'posted_ids': json.dumps(post.posted_ids),
            'error_message': post.error_message,
            'metadata': json.dumps(post.metadata),
            'style': post.style,
            'original_content': post.original_content
        }
    
    def _from_dict(self, row: tuple) -> ScheduledPost:
        """Convert database row to ScheduledPost"""
        return ScheduledPost(
            id=row[0],
            content=row[1],
            platforms=json.loads(row[2]),
            scheduled_time=datetime.fromisoformat(row[3]),
            status=PostStatus(row[4]),
            created_at=datetime.fromisoformat(row[5]),
            created_by=row[6],
            posted_at=datetime.fromisoformat(row[7]) if row[7] else None,
            posted_ids=json.loads(row[8]) if row[8] else {},
            error_message=row[9],
            metadata=json.loads(row[10]) if row[10] else {},
            style=row[11],
            original_content=row[12]
        )
    
    @monitor_performance("schedule_post")
    def schedule_post(
        self,
        content: str,
        scheduled_time: datetime,
        platforms: Optional[List[str]] = None,
        style: Optional[ContentStyle] = None,
        original_content: Optional[str] = None,
        created_by: Optional[str] = None,
        metadata: Optional[Dict] = None
    ) -> str:
        """
        Schedule a post for future publishing.
        
        Args:
            content: Content to post
            scheduled_time: When to publish
            platforms: List of platforms to post to
            style: Content style (for rewording)
            original_content: Original content before rewording
            created_by: User ID who scheduled
            metadata: Additional metadata
        
        Returns:
            Post ID
        """
        if platforms is None:
            platforms = ["mastodon"]
        
        # Generate unique ID
        post_id = str(uuid.uuid4())[:16]
        
        # Validate scheduled time
        if scheduled_time <= datetime.utcnow():
            raise ValueError("Scheduled time must be in the future")
        
        post = ScheduledPost(
            id=post_id,
            content=content,
            platforms=platforms,
            scheduled_time=scheduled_time,
            status=PostStatus.PENDING,
            created_at=datetime.utcnow(),
            created_by=created_by,
            metadata=metadata or {},
            style=style.value if style else None,
            original_content=original_content
        )
        
        # Insert into database
        data = self._to_dict(post)
        sqlite_manager.execute(f"""
            INSERT INTO {self.table_name}
            (id, content, platforms, scheduled_time, status, created_at, 
             created_by, metadata, style, original_content)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            data['id'], data['content'], data['platforms'],
            data['scheduled_time'], data['status'], data['created_at'],
            data['created_by'], data['metadata'], data['style'],
            data['original_content']
        ))
        
        logger.info("Post scheduled",
                   post_id=post_id,
                   scheduled_time=scheduled_time,
                   platforms=platforms)
        
        return post_id
    
    def get_post(self, post_id: str) -> Optional[ScheduledPost]:
        """Get scheduled post by ID"""
        row = sqlite_manager.fetch_one(
            f"SELECT * FROM {self.table_name} WHERE id = ?",
            (post_id,)
        )
        
        if row:
            return self._from_dict(row)
        return None
    
    def get_upcoming_posts(self, limit: int = 50) -> List[ScheduledPost]:
        """Get upcoming scheduled posts"""
        rows = sqlite_manager.fetch_all(f"""
            SELECT * FROM {self.table_name}
            WHERE status = 'pending'
            AND scheduled_time > ?
            ORDER BY scheduled_time ASC
            LIMIT ?
        """, (datetime.utcnow().isoformat(), limit))
        
        return [self._from_dict(row) for row in rows]
    
    def get_posts_for_date(self, date: datetime) -> List[ScheduledPost]:
        """Get all posts for a specific date"""
        start = date.replace(hour=0, minute=0, second=0, microsecond=0)
        end = date.replace(hour=23, minute=59, second=59, microsecond=999999)
        
        rows = sqlite_manager.fetch_all(f"""
            SELECT * FROM {self.table_name}
            WHERE scheduled_time >= ? AND scheduled_time <= ?
            ORDER BY scheduled_time ASC
        """, (start.isoformat(), end.isoformat()))
        
        return [self._from_dict(row) for row in rows]
    
    def get_calendar_view(
        self,
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, List[ScheduledPost]]:
        """
        Get calendar view of scheduled posts.
        
        Returns dict with date strings as keys and posts as values.
        """
        rows = sqlite_manager.fetch_all(f"""
            SELECT * FROM {self.table_name}
            WHERE scheduled_time >= ? AND scheduled_time <= ?
            ORDER BY scheduled_time ASC
        """, (start_date.isoformat(), end_date.isoformat()))
        
        posts = [self._from_dict(row) for row in rows]
        
        # Group by date
        calendar = {}
        for post in posts:
            date_key = post.scheduled_time.strftime("%Y-%m-%d")
            if date_key not in calendar:
                calendar[date_key] = []
            calendar[date_key].append(post)
        
        return calendar
    
    def update_status(
        self,
        post_id: str,
        status: PostStatus,
        error_message: Optional[str] = None,
        posted_ids: Optional[Dict[str, str]] = None
    ):
        """Update post status"""
        updates = ["status = ?"]
        params = [status.value]
        
        if error_message:
            updates.append("error_message = ?")
            params.append(error_message)
        
        if posted_ids:
            updates.append("posted_ids = ?")
            params.append(json.dumps(posted_ids))
        
        if status == PostStatus.POSTED:
            updates.append("posted_at = ?")
            params.append(datetime.utcnow().isoformat())
        
        params.append(post_id)
        
        sqlite_manager.execute(f"""
            UPDATE {self.table_name}
            SET {', '.join(updates)}
            WHERE id = ?
        """, params)
        
        logger.info("Post status updated",
                   post_id=post_id,
                   status=status.value)
    
    def cancel_post(self, post_id: str) -> bool:
        """Cancel a scheduled post"""
        post = self.get_post(post_id)
        
        if not post:
            return False
        
        if post.status != PostStatus.PENDING:
            logger.warning("Cannot cancel post - not pending",
                          post_id=post_id,
                          status=post.status.value)
            return False
        
        self.update_status(post_id, PostStatus.CANCELLED)
        logger.info("Post cancelled", post_id=post_id)
        
        return True
    
    def delete_post(self, post_id: str) -> bool:
        """Delete a scheduled post"""
        sqlite_manager.execute(
            f"DELETE FROM {self.table_name} WHERE id = ?",
            (post_id,)
        )
        logger.info("Post deleted", post_id=post_id)
        return True
    
    async def _execute_post(self, post: ScheduledPost) -> bool:
        """Execute posting to all platforms"""
        logger.info("Executing scheduled post",
                   post_id=post.id,
                   platforms=post.platforms)
        
        # Update status to publishing
        self.update_status(post.id, PostStatus.PUBLISHING)
        
        posted_ids = {}
        errors = []
        
        try:
            for platform in post.platforms:
                try:
                    if platform == "mastodon":
                        result = await mastodon.post(post.content)
                        if result.success:
                            posted_ids["mastodon"] = result.post_id or ""
                        else:
                            errors.append(f"Mastodon: {result.error}")
                    
                    elif platform == "twitter":
                        # Would need Twitter API integration
                        errors.append("Twitter posting not yet implemented")
                    
                    elif platform == "lemmy":
                        # Lemmy requires community ID
                        community_id = post.metadata.get("lemmy_community_id")
                        if community_id:
                            title = post.metadata.get("title", "Shared via delPHI")
                            result = await lemmy.create_post(
                                community_id=int(community_id),
                                title=title,
                                body=post.content
                            )
                            if result.success:
                                posted_ids["lemmy"] = result.post_id or ""
                            else:
                                errors.append(f"Lemmy: {result.error}")
                        else:
                            errors.append("Lemmy community ID required")
                    
                    elif platform == "bluesky":
                        if not BLUESKY_AVAILABLE or not bluesky_client:
                            errors.append("Bluesky client not available")
                        else:
                            result = await bluesky_client.create_post(post.content)
                            if result.get("success"):
                                posted_ids["bluesky"] = result.get("uri", "")
                            else:
                                errors.append(f"Bluesky: {result.get('error', 'Unknown error')}")
                    
                    else:
                        errors.append(f"Unknown platform: {platform}")
                    
                    # Small delay between platforms
                    await asyncio.sleep(1)
                    
                except Exception as e:
                    logger.error("Platform posting failed",
                               platform=platform,
                               error=str(e))
                    errors.append(f"{platform}: {str(e)}")
            
            if errors:
                error_msg = "; ".join(errors)
                self.update_status(
                    post.id,
                    PostStatus.FAILED,
                    error_message=error_msg,
                    posted_ids=posted_ids if posted_ids else None
                )
                return False
            else:
                self.update_status(
                    post.id,
                    PostStatus.POSTED,
                    posted_ids=posted_ids
                )
                logger.info("Post published successfully",
                           post_id=post.id,
                           platforms=list(posted_ids.keys()))
                return True
                
        except Exception as e:
            logger.error("Post execution failed",
                        post_id=post.id,
                        error=str(e))
            self.update_status(
                post.id,
                PostStatus.FAILED,
                error_message=str(e)
            )
            return False
    
    async def _scheduler_loop(self):
        """Background scheduler loop"""
        logger.info("Scheduler loop started")
        
        while self._running:
            try:
                now = datetime.utcnow()
                
                # Get posts due in the next 2 minutes
                rows = sqlite_manager.fetch_all(f"""
                    SELECT * FROM {self.table_name}
                    WHERE status = 'pending'
                    AND scheduled_time <= ?
                    AND scheduled_time > ?
                    ORDER BY scheduled_time ASC
                """, (
                    (now + timedelta(minutes=2)).isoformat(),
                    (now - timedelta(minutes=1)).isoformat()
                ))
                
                posts = [self._from_dict(row) for row in rows]
                
                if posts:
                    logger.info("Found posts to publish", count=len(posts))
                    
                    # Execute posts concurrently
                    tasks = [self._execute_post(post) for post in posts]
                    results = await asyncio.gather(*tasks, return_exceptions=True)
                    
                    for post, result in zip(posts, results):
                        if isinstance(result, Exception):
                            logger.error("Post execution error",
                                       post_id=post.id,
                                       error=str(result))
                
                # Check every 30 seconds
                await asyncio.sleep(30)
                
            except Exception as e:
                logger.error("Scheduler loop error", error=str(e))
                await asyncio.sleep(30)
        
        logger.info("Scheduler loop stopped")
    
    async def start_scheduler(self):
        """Start background scheduler"""
        if self._running:
            logger.warning("Scheduler already running")
            return
        
        self._running = True
        self._task = asyncio.create_task(self._scheduler_loop())
        logger.info("Content scheduler started")
    
    async def stop_scheduler(self):
        """Stop background scheduler"""
        if not self._running:
            return
        
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        
        logger.info("Content scheduler stopped")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get scheduler statistics"""
        # Count by status
        status_counts = {}
        for status in PostStatus:
            row = sqlite_manager.fetch_one(
                f"SELECT COUNT(*) FROM {self.table_name} WHERE status = ?",
                (status.value,)
            )
            status_counts[status.value] = row[0] if row else 0
        
        # Posts today
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        row = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.table_name} WHERE scheduled_time >= ?",
            (today_start.isoformat(),)
        )
        today_count = row[0] if row else 0
        
        # Upcoming posts
        upcoming = sqlite_manager.fetch_one(
            f"SELECT COUNT(*) FROM {self.table_name} WHERE status = 'pending' AND scheduled_time > ?",
            (datetime.utcnow().isoformat(),)
        )
        upcoming_count = upcoming[0] if upcoming else 0
        
        return {
            "total_posts": sum(status_counts.values()),
            "by_status": status_counts,
            "posts_today": today_count,
            "upcoming_posts": upcoming_count,
            "scheduler_running": self._running
        }
    
    def reschedule_post(
        self,
        post_id: str,
        new_time: datetime
    ) -> bool:
        """Reschedule a pending post"""
        post = self.get_post(post_id)
        
        if not post:
            return False
        
        if post.status != PostStatus.PENDING:
            logger.warning("Can only reschedule pending posts",
                          post_id=post_id,
                          status=post.status.value)
            return False
        
        sqlite_manager.execute(f"""
            UPDATE {self.table_name}
            SET scheduled_time = ?
            WHERE id = ?
        """, (new_time.isoformat(), post_id))
        
        logger.info("Post rescheduled",
                   post_id=post_id,
                   new_time=new_time)
        
        return True
    
    def duplicate_post(self, post_id: str, 
                      new_time: Optional[datetime] = None) -> Optional[str]:
        """Duplicate a scheduled post"""
        post = self.get_post(post_id)
        
        if not post:
            return None
        
        # Schedule for new time or 1 hour from now
        scheduled_time = new_time or (datetime.utcnow() + timedelta(hours=1))
        
        return self.schedule_post(
            content=post.content,
            scheduled_time=scheduled_time,
            platforms=post.platforms,
            style=ContentStyle(post.style) if post.style else None,
            original_content=post.original_content,
            metadata=post.metadata
        )


# Global scheduler instance
scheduler = ContentScheduler()


# Convenience functions
async def schedule_content(
    content: str,
    scheduled_time: datetime,
    platforms: Optional[List[str]] = None,
    **kwargs
) -> str:
    """Schedule content for posting"""
    return scheduler.schedule_post(
        content=content,
        scheduled_time=scheduled_time,
        platforms=platforms,
        **kwargs
    )


def get_upcoming_posts(limit: int = 50) -> List[ScheduledPost]:
    """Get upcoming scheduled posts"""
    return scheduler.get_upcoming_posts(limit)


def get_calendar(
    start_date: datetime,
    end_date: datetime
) -> Dict[str, List[ScheduledPost]]:
    """Get calendar view"""
    return scheduler.get_calendar_view(start_date, end_date)


# Initialize on module load
logger.info("Content scheduler module loaded")
