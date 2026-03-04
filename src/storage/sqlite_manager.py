"""
delPHI Oracle - SQLite Storage Manager
Handles structured data storage with SQLite for posts, profiles, and metadata
"""

import sqlite3
import json
from typing import List, Dict, Optional, Any, Tuple
from datetime import datetime
from pathlib import Path
import hashlib
from contextlib import contextmanager

from ..core.config import config, get_storage_path
from ..core.logging import logger, monitor_performance, StorageError

class SQLiteManager:
    """Manages SQLite database operations for delPHI Oracle"""
    
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or get_storage_path("delPHI.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_database()
    
    def _init_database(self):
        """Initialize database with required tables"""
        with self.get_connection() as conn:
            # Posts table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS posts (
                    id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    source_id TEXT,
                    author TEXT,
                    content TEXT,
                    title TEXT,
                    url TEXT,
                    timestamp DATETIME,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    metrics TEXT,  -- JSON
                    tags TEXT,     -- JSON
                    raw_data TEXT, -- JSON
                    content_hash TEXT,
                    UNIQUE(source, source_id)
                )
            """)
            
            # Profiles table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS profiles (
                    username TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    display_name TEXT,
                    bio TEXT,
                    followers_count INTEGER,
                    following_count INTEGER,
                    posts_count INTEGER,
                    verified BOOLEAN,
                    created_at DATETIME,
                    last_updated DATETIME DEFAULT CURRENT_TIMESTAMP,
                    profile_data TEXT,  -- JSON
                    UNIQUE(username, source)
                )
            """)
            
            # Profile snapshots for tracking changes
            conn.execute("""
                CREATE TABLE IF NOT EXISTS profile_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL,
                    source TEXT NOT NULL,
                    snapshot_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                    followers_count INTEGER,
                    following_count INTEGER,
                    posts_count INTEGER,
                    bio_hash TEXT,
                    changes TEXT,  -- JSON of detected changes
                    FOREIGN KEY (username) REFERENCES profiles (username)
                )
            """)
            
            # Interactions table for graph data
            conn.execute("""
                CREATE TABLE IF NOT EXISTS interactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_user TEXT NOT NULL,
                    target_user TEXT,
                    post_id TEXT,
                    interaction_type TEXT NOT NULL,  -- reply, retweet, mention, like
                    timestamp DATETIME,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    metadata TEXT  -- JSON
                )
            """)
            
            # RSS feeds tracking
            conn.execute("""
                CREATE TABLE IF NOT EXISTS rss_feeds (
                    url TEXT PRIMARY KEY,
                    title TEXT,
                    description TEXT,
                    last_check DATETIME,
                    last_item_count INTEGER,
                    status TEXT,  -- active, error, disabled
                    tags TEXT,    -- JSON
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Processing checkpoints
            conn.execute("""
                CREATE TABLE IF NOT EXISTS checkpoints (
                    key TEXT PRIMARY KEY,
                    value TEXT,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Create indexes for performance
            conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_author ON posts(author)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_timestamp ON posts(timestamp)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_source ON posts(source)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_content_hash ON posts(content_hash)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_interactions_source_user ON interactions(source_user)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_interactions_target_user ON interactions(target_user)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_interactions_type ON interactions(interaction_type)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_profile_snapshots_username ON profile_snapshots(username)")
            
            conn.commit()
        
        logger.info("SQLite database initialized", db_path=str(self.db_path))
    
    @contextmanager
    def get_connection(self):
        """Get database connection with proper error handling"""
        conn = None
        try:
            conn = sqlite3.connect(str(self.db_path), timeout=30.0)
            conn.row_factory = sqlite3.Row  # Enable dict-like access
            yield conn
        except Exception as e:
            if conn:
                conn.rollback()
            logger.error("Database operation failed", error=str(e))
            raise StorageError(f"Database error: {str(e)}")
        finally:
            if conn:
                conn.close()
    
    def _generate_content_hash(self, content: str) -> str:
        """Generate hash for content deduplication"""
        return hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]
    
    @monitor_performance("sqlite_save_post")
    def save_post(self, post_data: Dict) -> bool:
        """Save post to database, returns True if new post"""
        try:
            # Generate content hash for deduplication
            content = post_data.get("content", "")
            content_hash = self._generate_content_hash(content)
            
            with self.get_connection() as conn:
                # Check if post already exists
                existing = conn.execute(
                    "SELECT id FROM posts WHERE source = ? AND source_id = ?",
                    (post_data.get("source"), post_data.get("source_id"))
                ).fetchone()
                
                if existing:
                    logger.debug("Post already exists", post_id=existing["id"])
                    return False
                
                # Insert new post
                conn.execute("""
                    INSERT INTO posts (
                        id, source, source_id, author, content, title, url, 
                        timestamp, metrics, tags, raw_data, content_hash
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    post_data.get("id", f"{post_data.get('source')}_{post_data.get('source_id')}"),
                    post_data.get("source"),
                    post_data.get("source_id"),
                    post_data.get("author"),
                    content,
                    post_data.get("title"),
                    post_data.get("url"),
                    post_data.get("timestamp"),
                    json.dumps(post_data.get("metrics", {})),
                    json.dumps(post_data.get("tags", [])),
                    json.dumps(post_data.get("raw", {})),
                    content_hash
                ))
                
                conn.commit()
                logger.debug("Post saved", 
                           post_id=post_data.get("id"),
                           author=post_data.get("author"),
                           source=post_data.get("source"))
                return True
                
        except Exception as e:
            logger.error("Failed to save post", error=str(e), post_data=post_data)
            raise StorageError(f"Failed to save post: {str(e)}")
    
    @monitor_performance("sqlite_save_posts_batch")
    def save_posts_batch(self, posts: List[Dict]) -> int:
        """Save multiple posts in batch, returns count of new posts"""
        new_count = 0
        
        with self.get_connection() as conn:
            for post_data in posts:
                try:
                    content = post_data.get("content", "")
                    content_hash = self._generate_content_hash(content)
                    
                    # Check if exists
                    existing = conn.execute(
                        "SELECT id FROM posts WHERE source = ? AND source_id = ?",
                        (post_data.get("source"), post_data.get("source_id"))
                    ).fetchone()
                    
                    if not existing:
                        conn.execute("""
                            INSERT INTO posts (
                                id, source, source_id, author, content, title, url, 
                                timestamp, metrics, tags, raw_data, content_hash
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            post_data.get("id", f"{post_data.get('source')}_{post_data.get('source_id')}"),
                            post_data.get("source"),
                            post_data.get("source_id"),
                            post_data.get("author"),
                            content,
                            post_data.get("title"),
                            post_data.get("url"),
                            post_data.get("timestamp"),
                            json.dumps(post_data.get("metrics", {})),
                            json.dumps(post_data.get("tags", [])),
                            json.dumps(post_data.get("raw", {})),
                            content_hash
                        ))
                        new_count += 1
                
                except Exception as e:
                    logger.warning("Failed to save post in batch", 
                                 error=str(e), 
                                 post_id=post_data.get("id"))
            
            conn.commit()
        
        logger.info("Batch post save completed", 
                   total_posts=len(posts), 
                   new_posts=new_count)
        return new_count
    
    def get_posts(self, 
                  author: Optional[str] = None,
                  source: Optional[str] = None,
                  since: Optional[datetime] = None,
                  until: Optional[datetime] = None,
                  limit: int = 100,
                  offset: int = 0) -> List[Dict]:
        """Retrieve posts with filtering"""
        
        query = "SELECT * FROM posts WHERE 1=1"
        params = []
        
        if author:
            query += " AND author = ?"
            params.append(author)
        
        if source:
            query += " AND source = ?"
            params.append(source)
        
        if since:
            query += " AND timestamp >= ?"
            params.append(since.isoformat())
        
        if until:
            query += " AND timestamp <= ?"
            params.append(until.isoformat())
        
        query += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        
        with self.get_connection() as conn:
            rows = conn.execute(query, params).fetchall()
            
            posts = []
            for row in rows:
                post = dict(row)
                # Parse JSON fields
                post["metrics"] = json.loads(post["metrics"]) if post["metrics"] else {}
                post["tags"] = json.loads(post["tags"]) if post["tags"] else []
                post["raw"] = json.loads(post["raw_data"]) if post["raw_data"] else {}
                del post["raw_data"]  # Remove internal field
                posts.append(post)
            
            return posts
    
    @monitor_performance("sqlite_save_profile")
    def save_profile(self, profile_data: Dict) -> Dict:
        """Save profile and detect changes"""
        username = profile_data.get("username")
        source = profile_data.get("source", "unknown")
        
        if not username:
            raise StorageError("Username is required for profile")
        
        with self.get_connection() as conn:
            # Get existing profile
            existing = conn.execute(
                "SELECT * FROM profiles WHERE username = ? AND source = ?",
                (username, source)
            ).fetchone()
            
            changes = {}
            
            if existing:
                # Detect changes
                old_followers = existing["followers_count"] or 0
                new_followers = profile_data.get("followers_count", 0)
                if old_followers != new_followers:
                    changes["followers"] = {"old": old_followers, "new": new_followers}
                
                old_following = existing["following_count"] or 0
                new_following = profile_data.get("following_count", 0)
                if old_following != new_following:
                    changes["following"] = {"old": old_following, "new": new_following}
                
                old_bio = existing["bio"] or ""
                new_bio = profile_data.get("bio", "")
                if old_bio != new_bio:
                    changes["bio"] = {"old": old_bio, "new": new_bio}
                
                # Update existing profile
                conn.execute("""
                    UPDATE profiles SET 
                        display_name = ?, bio = ?, followers_count = ?, 
                        following_count = ?, posts_count = ?, verified = ?,
                        last_updated = CURRENT_TIMESTAMP, profile_data = ?
                    WHERE username = ? AND source = ?
                """, (
                    profile_data.get("display_name"),
                    profile_data.get("bio"),
                    profile_data.get("followers_count"),
                    profile_data.get("following_count"),
                    profile_data.get("posts_count"),
                    profile_data.get("verified", False),
                    json.dumps(profile_data.get("raw", {})),
                    username,
                    source
                ))
            else:
                # Insert new profile
                conn.execute("""
                    INSERT INTO profiles (
                        username, source, display_name, bio, followers_count,
                        following_count, posts_count, verified, created_at, profile_data
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    username,
                    source,
                    profile_data.get("display_name"),
                    profile_data.get("bio"),
                    profile_data.get("followers_count"),
                    profile_data.get("following_count"),
                    profile_data.get("posts_count"),
                    profile_data.get("verified", False),
                    profile_data.get("created_at"),
                    json.dumps(profile_data.get("raw", {}))
                ))
                changes["created"] = True
            
            # Save snapshot if there are changes
            if changes:
                bio_hash = self._generate_content_hash(profile_data.get("bio", ""))
                conn.execute("""
                    INSERT INTO profile_snapshots (
                        username, source, followers_count, following_count,
                        posts_count, bio_hash, changes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    username,
                    source,
                    profile_data.get("followers_count"),
                    profile_data.get("following_count"),
                    profile_data.get("posts_count"),
                    bio_hash,
                    json.dumps(changes)
                ))
            
            conn.commit()
            
            logger.info("Profile saved", 
                       username=username, 
                       source=source,
                       changes_detected=len(changes))
            
            return changes
    
    def get_profile_changes(self, username: str, source: str = "nitter", 
                          limit: int = 10) -> List[Dict]:
        """Get profile change history"""
        with self.get_connection() as conn:
            rows = conn.execute("""
                SELECT * FROM profile_snapshots 
                WHERE username = ? AND source = ?
                ORDER BY snapshot_time DESC 
                LIMIT ?
            """, (username, source, limit)).fetchall()
            
            snapshots = []
            for row in rows:
                snapshot = dict(row)
                snapshot["changes"] = json.loads(snapshot["changes"]) if snapshot["changes"] else {}
                snapshots.append(snapshot)
            
            return snapshots
    
    def save_interaction(self, interaction_data: Dict):
        """Save interaction for graph building"""
        with self.get_connection() as conn:
            conn.execute("""
                INSERT INTO interactions (
                    source_user, target_user, post_id, interaction_type,
                    timestamp, metadata
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                interaction_data.get("source_user"),
                interaction_data.get("target_user"),
                interaction_data.get("post_id"),
                interaction_data.get("interaction_type"),
                interaction_data.get("timestamp"),
                json.dumps(interaction_data.get("metadata", {}))
            ))
            conn.commit()
    
    def get_interactions(self, username: Optional[str] = None, 
                        interaction_type: Optional[str] = None,
                        limit: int = 1000) -> List[Dict]:
        """Get interactions for graph analysis"""
        query = "SELECT * FROM interactions WHERE 1=1"
        params = []
        
        if username:
            query += " AND (source_user = ? OR target_user = ?)"
            params.extend([username, username])
        
        if interaction_type:
            query += " AND interaction_type = ?"
            params.append(interaction_type)
        
        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)
        
        with self.get_connection() as conn:
            rows = conn.execute(query, params).fetchall()
            
            interactions = []
            for row in rows:
                interaction = dict(row)
                interaction["metadata"] = json.loads(interaction["metadata"]) if interaction["metadata"] else {}
                interactions.append(interaction)
            
            return interactions
    
    def set_checkpoint(self, key: str, value: Any):
        """Set processing checkpoint"""
        with self.get_connection() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO checkpoints (key, value, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
            """, (key, json.dumps(value)))
            conn.commit()
    
    def get_checkpoint(self, key: str) -> Any:
        """Get processing checkpoint"""
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT value FROM checkpoints WHERE key = ?", 
                (key,)
            ).fetchone()
            
            if row:
                return json.loads(row["value"])
            return None
    
    def get_stats(self) -> Dict:
        """Get database statistics"""
        with self.get_connection() as conn:
            stats = {}

            # Post counts by source
            post_counts = conn.execute("""
                SELECT source, COUNT(*) as count
                FROM posts
                GROUP BY source
            """).fetchall()
            stats["posts_by_source"] = {row["source"]: row["count"] for row in post_counts}

            # Total posts
            total_posts = conn.execute("SELECT COUNT(*) as count FROM posts").fetchone()
            stats["total_posts"] = total_posts["count"]

            # Total profiles
            total_profiles = conn.execute("SELECT COUNT(*) as count FROM profiles").fetchone()
            stats["total_profiles"] = total_profiles["count"]

            # Recent activity (last 24 hours)
            recent_posts = conn.execute("""
                SELECT COUNT(*) as count FROM posts
                WHERE created_at > datetime('now', '-1 day')
            """).fetchone()
            stats["recent_posts_24h"] = recent_posts["count"]

            # Database size
            db_size = Path(self.db_path).stat().st_size
            stats["db_size_mb"] = round(db_size / (1024 * 1024), 2)

            return stats
    
    def execute(self, query: str, params: tuple = ()) -> Optional[sqlite3.Cursor]:
        """
        Execute a SQL query.
        
        Args:
            query: SQL query to execute
            params: Query parameters
        
        Returns:
            Cursor object or None for INSERT/UPDATE/DELETE
        """
        with self.get_connection() as conn:
            cursor = conn.execute(query, params)
            conn.commit()
            return cursor
    
    def fetch_one(self, query: str, params: tuple = ()) -> Optional[sqlite3.Row]:
        """
        Fetch one row from database.
        
        Args:
            query: SQL query
            params: Query parameters
        
        Returns:
            Single row or None
        """
        with self.get_connection() as conn:
            return conn.execute(query, params).fetchone()
    
    def fetch_all(self, query: str, params: tuple = ()) -> List[sqlite3.Row]:
        """
        Fetch all rows from database.
        
        Args:
            query: SQL query
            params: Query parameters
        
        Returns:
            List of rows
        """
        with self.get_connection() as conn:
            return conn.execute(query, params).fetchall()

# Global SQLite manager instance
sqlite_manager = SQLiteManager()
