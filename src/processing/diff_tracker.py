"""
delPHI Oracle - Diff Tracker
Tracks changes in profiles, posts, and content over time
"""

import asyncio
from typing import List, Dict, Optional, Any
from datetime import datetime, timedelta
from dataclasses import dataclass
import json
import difflib

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.sqlite_manager import sqlite_manager
from ..ingestion.source_manager import source_manager


@dataclass
class ProfileSnapshot:
    """Represents a profile snapshot at a point in time"""
    username: str
    platform: str
    timestamp: datetime
    bio: str
    display_name: str
    followers_count: int
    following_count: int
    posts_count: int
    verified: bool
    location: Optional[str]
    website: Optional[str]
    metadata: Dict[str, Any]


@dataclass
class ProfileDiff:
    """Represents changes between two profile snapshots"""
    username: str
    platform: str
    old_snapshot_time: datetime
    new_snapshot_time: datetime
    changes: Dict[str, Dict[str, Any]]
    change_count: int


@dataclass
class PostSnapshot:
    """Represents a post snapshot"""
    post_id: str
    platform: str
    timestamp: datetime
    content: str
    likes_count: int
    retweets_count: int
    replies_count: int
    is_deleted: bool
    metadata: Dict[str, Any]


class DiffTracker:
    """Tracks and analyzes changes over time"""

    def __init__(self):
        self.profiles_table = "diff_profile_snapshots"  # Use different table name to avoid conflicts
        self.posts_table = "diff_post_snapshots"
        self.diffs_table = "diff_profile_diffs"
        self._ensure_tables()
    
    def _ensure_tables(self):
        """Create tracking tables"""
        
        # Profile snapshots
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.profiles_table} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                platform TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                bio TEXT,
                display_name TEXT,
                followers_count INTEGER,
                following_count INTEGER,
                posts_count INTEGER,
                verified INTEGER DEFAULT 0,
                location TEXT,
                website TEXT,
                metadata TEXT,
                UNIQUE(username, platform, timestamp)
            )
        """)
        
        # Post snapshots
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.posts_table} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id TEXT NOT NULL,
                platform TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                content TEXT,
                likes_count INTEGER DEFAULT 0,
                retweets_count INTEGER DEFAULT 0,
                replies_count INTEGER DEFAULT 0,
                is_deleted INTEGER DEFAULT 0,
                metadata TEXT,
                UNIQUE(post_id, platform, timestamp)
            )
        """)
        
        # Profile diffs
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.diffs_table} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                platform TEXT NOT NULL,
                old_timestamp TEXT NOT NULL,
                new_timestamp TEXT NOT NULL,
                changes TEXT NOT NULL,
                change_count INTEGER,
                detected_at TEXT NOT NULL
            )
        """)
        
        # Create indexes
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_profile_user ON {self.profiles_table}(username, platform)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_profile_time ON {self.profiles_table}(timestamp)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_post_id ON {self.posts_table}(post_id, platform)"
        )
        sqlite_manager.execute(
            f"CREATE INDEX IF NOT EXISTS idx_post_time ON {self.posts_table}(timestamp)"
        )
    
    @monitor_performance("snapshot_profile")
    async def snapshot_profile(self, username: str, platform: str = 'nitter') -> Optional[ProfileSnapshot]:
        """Take a snapshot of a profile"""
        
        try:
            # Fetch profile data
            profile_data = await source_manager.get_user_profile(username)
            
            if not profile_data:
                logger.warning("Profile not found", username=username)
                return None
            
            timestamp = datetime.utcnow()
            
            # Extract profile fields
            bio = profile_data.get('bio', '')
            display_name = profile_data.get('display_name', username)
            followers_count = profile_data.get('followers_count', 0)
            following_count = profile_data.get('following_count', 0)
            posts_count = profile_data.get('posts_count', 0)
            verified = profile_data.get('verified', False)
            location = profile_data.get('location')
            website = profile_data.get('website')
            
            # Store additional metadata
            metadata = {
                'avatar_url': profile_data.get('avatar_url'),
                'banner_url': profile_data.get('banner_url'),
                'joined_date': profile_data.get('joined_date')
            }
            
            # Store snapshot
            sqlite_manager.execute(f"""
                INSERT INTO {self.profiles_table}
                (username, platform, timestamp, bio, display_name, 
                 followers_count, following_count, posts_count, verified,
                 location, website, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                username,
                platform,
                timestamp.isoformat(),
                bio,
                display_name,
                followers_count,
                following_count,
                posts_count,
                1 if verified else 0,
                location,
                website,
                json.dumps(metadata)
            ))
            
            logger.info("Profile snapshot created", 
                       username=username,
                       platform=platform)
            
            snapshot = ProfileSnapshot(
                username=username,
                platform=platform,
                timestamp=timestamp,
                bio=bio,
                display_name=display_name,
                followers_count=followers_count,
                following_count=following_count,
                posts_count=posts_count,
                verified=verified,
                location=location,
                website=website,
                metadata=metadata
            )
            
            return snapshot
            
        except Exception as e:
            logger.error("Profile snapshot failed", 
                        username=username, 
                        error=str(e))
            return None
    
    def get_profile_snapshots(self, username: str, platform: str = 'nitter',
                             limit: int = 10) -> List[ProfileSnapshot]:
        """Get recent snapshots for a profile"""
        
        query = f"""
            SELECT * FROM {self.profiles_table}
            WHERE username = ? AND platform = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """
        
        rows = sqlite_manager.fetch_all(query, (username, platform, limit))
        
        snapshots = []
        for row in rows:
            snapshot = ProfileSnapshot(
                username=row[1],
                platform=row[2],
                timestamp=datetime.fromisoformat(row[3]),
                bio=row[4],
                display_name=row[5],
                followers_count=row[6],
                following_count=row[7],
                posts_count=row[8],
                verified=bool(row[9]),
                location=row[10],
                website=row[11],
                metadata=json.loads(row[12]) if row[12] else {}
            )
            snapshots.append(snapshot)
        
        return snapshots
    
    @monitor_performance("detect_profile_changes")
    def detect_profile_changes(self, username: str, platform: str = 'nitter') -> Optional[ProfileDiff]:
        """Detect changes between the two most recent snapshots"""
        
        snapshots = self.get_profile_snapshots(username, platform, limit=2)
        
        if len(snapshots) < 2:
            logger.debug("Not enough snapshots for diff", 
                        username=username,
                        snapshot_count=len(snapshots))
            return None
        
        new_snapshot = snapshots[0]
        old_snapshot = snapshots[1]
        
        changes = {}
        
        # Check each field for changes
        fields_to_check = [
            ('bio', 'Bio'),
            ('display_name', 'Display Name'),
            ('followers_count', 'Followers'),
            ('following_count', 'Following'),
            ('posts_count', 'Posts'),
            ('verified', 'Verified Status'),
            ('location', 'Location'),
            ('website', 'Website')
        ]
        
        for field, label in fields_to_check:
            old_value = getattr(old_snapshot, field)
            new_value = getattr(new_snapshot, field)
            
            if old_value != new_value:
                change_data = {
                    'old': old_value,
                    'new': new_value,
                    'label': label
                }
                
                # For text fields, calculate diff
                if isinstance(old_value, str) and isinstance(new_value, str):
                    diff = list(difflib.unified_diff(
                        old_value.splitlines(),
                        new_value.splitlines(),
                        lineterm=''
                    ))
                    if diff:
                        change_data['diff'] = '\n'.join(diff)
                
                # For numeric fields, calculate delta
                elif isinstance(old_value, (int, float)) and isinstance(new_value, (int, float)):
                    change_data['delta'] = new_value - old_value
                    change_data['percent_change'] = ((new_value - old_value) / old_value * 100) if old_value != 0 else 0
                
                changes[field] = change_data
        
        if not changes:
            logger.debug("No changes detected", username=username)
            return None
        
        # Store diff
        detected_at = datetime.utcnow()
        
        sqlite_manager.execute(f"""
            INSERT INTO {self.diffs_table}
            (username, platform, old_timestamp, new_timestamp, changes, change_count, detected_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            username,
            platform,
            old_snapshot.timestamp.isoformat(),
            new_snapshot.timestamp.isoformat(),
            json.dumps(changes),
            len(changes),
            detected_at.isoformat()
        ))
        
        logger.info("Profile changes detected", 
                   username=username,
                   change_count=len(changes),
                   changes=list(changes.keys()))
        
        diff = ProfileDiff(
            username=username,
            platform=platform,
            old_snapshot_time=old_snapshot.timestamp,
            new_snapshot_time=new_snapshot.timestamp,
            changes=changes,
            change_count=len(changes)
        )
        
        return diff
    
    @monitor_performance("snapshot_post")
    async def snapshot_post(self, post_id: str, platform: str = 'nitter') -> Optional[PostSnapshot]:
        """Take a snapshot of a post"""
        
        try:
            # Fetch post data
            post_data = await source_manager.get_post(post_id)
            
            if not post_data:
                # Post might be deleted
                timestamp = datetime.utcnow()
                
                sqlite_manager.execute(f"""
                    INSERT INTO {self.posts_table}
                    (post_id, platform, timestamp, is_deleted, metadata)
                    VALUES (?, ?, ?, 1, ?)
                """, (post_id, platform, timestamp.isoformat(), '{}'))
                
                logger.info("Post marked as deleted", post_id=post_id)
                
                return PostSnapshot(
                    post_id=post_id,
                    platform=platform,
                    timestamp=timestamp,
                    content='',
                    likes_count=0,
                    retweets_count=0,
                    replies_count=0,
                    is_deleted=True,
                    metadata={}
                )
            
            timestamp = datetime.utcnow()
            
            content = post_data.get('text', '')
            likes_count = post_data.get('likes', 0)
            retweets_count = post_data.get('retweets', 0)
            replies_count = post_data.get('replies', 0)
            
            metadata = {
                'author': post_data.get('author', {}).get('username'),
                'created_at': post_data.get('created_at')
            }
            
            # Store snapshot
            sqlite_manager.execute(f"""
                INSERT INTO {self.posts_table}
                (post_id, platform, timestamp, content, likes_count, 
                 retweets_count, replies_count, is_deleted, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
            """, (
                post_id,
                platform,
                timestamp.isoformat(),
                content,
                likes_count,
                retweets_count,
                replies_count,
                json.dumps(metadata)
            ))
            
            logger.info("Post snapshot created", post_id=post_id)
            
            snapshot = PostSnapshot(
                post_id=post_id,
                platform=platform,
                timestamp=timestamp,
                content=content,
                likes_count=likes_count,
                retweets_count=retweets_count,
                replies_count=replies_count,
                is_deleted=False,
                metadata=metadata
            )
            
            return snapshot
            
        except Exception as e:
            logger.error("Post snapshot failed", 
                        post_id=post_id, 
                        error=str(e))
            return None
    
    def get_post_snapshots(self, post_id: str, platform: str = 'nitter',
                          limit: int = 10) -> List[PostSnapshot]:
        """Get snapshots for a post"""
        
        query = f"""
            SELECT * FROM {self.posts_table}
            WHERE post_id = ? AND platform = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """
        
        rows = sqlite_manager.fetch_all(query, (post_id, platform, limit))
        
        snapshots = []
        for row in rows:
            snapshot = PostSnapshot(
                post_id=row[1],
                platform=row[2],
                timestamp=datetime.fromisoformat(row[3]),
                content=row[4] or '',
                likes_count=row[5],
                retweets_count=row[6],
                replies_count=row[7],
                is_deleted=bool(row[8]),
                metadata=json.loads(row[9]) if row[9] else {}
            )
            snapshots.append(snapshot)
        
        return snapshots
    
    def get_recent_diffs(self, username: Optional[str] = None,
                        limit: int = 20) -> List[ProfileDiff]:
        """Get recent profile diffs"""
        
        if username:
            query = f"""
                SELECT * FROM {self.diffs_table}
                WHERE username = ?
                ORDER BY detected_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (username, limit))
        else:
            query = f"""
                SELECT * FROM {self.diffs_table}
                ORDER BY detected_at DESC
                LIMIT ?
            """
            rows = sqlite_manager.fetch_all(query, (limit,))
        
        diffs = []
        for row in rows:
            diff = ProfileDiff(
                username=row[1],
                platform=row[2],
                old_snapshot_time=datetime.fromisoformat(row[3]),
                new_snapshot_time=datetime.fromisoformat(row[4]),
                changes=json.loads(row[5]),
                change_count=row[6]
            )
            diffs.append(diff)
        
        return diffs
    
    async def track_profiles(self, usernames: List[str], 
                            platform: str = 'nitter',
                            interval_hours: int = 24) -> Dict[str, Any]:
        """Track multiple profiles and detect changes"""
        
        results = {
            'snapshots_created': 0,
            'changes_detected': 0,
            'profiles_tracked': []
        }
        
        for username in usernames:
            try:
                # Check if enough time has passed since last snapshot
                recent_snapshots = self.get_profile_snapshots(username, platform, limit=1)
                
                if recent_snapshots:
                    last_snapshot_time = recent_snapshots[0].timestamp
                    time_since_last = datetime.utcnow() - last_snapshot_time
                    
                    if time_since_last.total_seconds() < (interval_hours * 3600):
                        logger.debug("Skipping profile, too soon since last snapshot", 
                                   username=username)
                        continue
                
                # Take new snapshot
                snapshot = await self.snapshot_profile(username, platform)
                
                if snapshot:
                    results['snapshots_created'] += 1
                    
                    # Detect changes
                    diff = self.detect_profile_changes(username, platform)
                    
                    if diff:
                        results['changes_detected'] += 1
                        results['profiles_tracked'].append({
                            'username': username,
                            'changes': diff.changes,
                            'change_count': diff.change_count
                        })
                
            except Exception as e:
                logger.error("Profile tracking failed", 
                           username=username, 
                           error=str(e))
        
        logger.info("Profile tracking completed", 
                   profiles=len(usernames),
                   snapshots=results['snapshots_created'],
                   changes=results['changes_detected'])
        
        return results


# Scheduled tracking function
async def scheduled_profile_tracking(usernames: List[str], 
                                    interval_hours: int = 24) -> Dict[str, Any]:
    """Run scheduled profile tracking - for cron/cloud scheduler"""
    
    tracker = DiffTracker()
    
    try:
        results = await tracker.track_profiles(usernames, interval_hours=interval_hours)
        return {
            'success': True,
            **results
        }
    except Exception as e:
        logger.error("Scheduled profile tracking failed", error=str(e))
        return {
            'success': False,
            'error': str(e)
        }


# Export instance
diff_tracker = DiffTracker()
