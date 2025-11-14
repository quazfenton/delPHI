"""
delPHI Oracle - Content Aggregator
Gathers content from multiple accounts, selects top topics, and creates synthesized threads
"""

import asyncio
from typing import List, Dict, Optional, Tuple, Any
from datetime import datetime, timedelta
from dataclasses import dataclass
from collections import Counter
import json

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans
from sklearn.decomposition import LatentDirichletAllocation
import numpy as np

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.sqlite_manager import sqlite_manager
from ..ingestion.source_manager import source_manager
from .reworder import AdvancedReworder, RewordingRequest, ContentStyle, Platform, thread_poster


@dataclass
class AggregationConfig:
    """Configuration for content aggregation"""
    accounts: List[str]
    posts_per_account: int = 10
    checkpoint_interval_days: int = 2
    num_topics: int = 3
    min_posts_for_topic: int = 5
    target_style: ContentStyle = ContentStyle.EXPLANATORY
    target_platform: Platform = Platform.TWITTER
    auto_post: bool = False


@dataclass
class TopicCluster:
    """Represents a discovered topic cluster"""
    topic_id: int
    keywords: List[str]
    posts: List[Dict[str, Any]]
    coherence_score: float
    total_engagement: int
    representative_text: str


class ContentAggregator:
    """Aggregates content from multiple sources and identifies key topics"""
    
    def __init__(self):
        self.db_table = "aggregation_checkpoints"
        self._ensure_checkpoint_table()
    
    def _ensure_checkpoint_table(self):
        """Create checkpoint table if it doesn't exist"""
        sqlite_manager.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.db_table} (
                account TEXT PRIMARY KEY,
                last_fetch_time TEXT NOT NULL,
                last_post_id TEXT,
                posts_collected INTEGER DEFAULT 0,
                last_aggregation_time TEXT,
                metadata TEXT
            )
        """)
    
    def get_checkpoint(self, account: str) -> Optional[Dict[str, Any]]:
        """Get checkpoint for an account"""
        result = sqlite_manager.fetch_one(
            f"SELECT * FROM {self.db_table} WHERE account = ?",
            (account,)
        )
        
        if result:
            return {
                'account': result[0],
                'last_fetch_time': datetime.fromisoformat(result[1]),
                'last_post_id': result[2],
                'posts_collected': result[3],
                'last_aggregation_time': datetime.fromisoformat(result[4]) if result[4] else None,
                'metadata': json.loads(result[5]) if result[5] else {}
            }
        return None
    
    def update_checkpoint(self, account: str, last_post_id: Optional[str] = None, 
                         posts_collected: int = 0, aggregation_done: bool = False):
        """Update checkpoint for an account"""
        now = datetime.utcnow().isoformat()
        
        existing = self.get_checkpoint(account)
        
        if existing:
            if aggregation_done:
                sqlite_manager.execute(
                    f"""UPDATE {self.db_table} 
                       SET last_fetch_time = ?, last_post_id = ?, 
                           posts_collected = posts_collected + ?, 
                           last_aggregation_time = ?
                       WHERE account = ?""",
                    (now, last_post_id, posts_collected, now, account)
                )
            else:
                sqlite_manager.execute(
                    f"""UPDATE {self.db_table} 
                       SET last_fetch_time = ?, last_post_id = ?, 
                           posts_collected = posts_collected + ?
                       WHERE account = ?""",
                    (now, last_post_id, posts_collected, account)
                )
        else:
            aggregation_time = now if aggregation_done else None
            sqlite_manager.execute(
                f"""INSERT INTO {self.db_table} 
                   (account, last_fetch_time, last_post_id, posts_collected, last_aggregation_time, metadata)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (account, now, last_post_id, posts_collected, aggregation_time, '{}')
            )
        
        logger.debug("Checkpoint updated", account=account, posts_collected=posts_collected)
    
    def should_aggregate(self, account: str, interval_days: int) -> bool:
        """Check if enough time has passed since last aggregation"""
        checkpoint = self.get_checkpoint(account)
        
        if not checkpoint or not checkpoint['last_aggregation_time']:
            return True
        
        time_since_last = datetime.utcnow() - checkpoint['last_aggregation_time']
        return time_since_last.total_seconds() > (interval_days * 24 * 3600)
    
    @monitor_performance("gather_posts")
    async def gather_posts_from_accounts(self, accounts: List[str], 
                                        posts_per_account: int = 10) -> Dict[str, List[Dict[str, Any]]]:
        """Gather recent posts from multiple accounts"""
        all_posts = {}
        
        for account in accounts:
            try:
                checkpoint = self.get_checkpoint(account)
                
                # Fetch posts from account
                posts = await source_manager.get_user_posts(account, count=posts_per_account)
                
                if posts:
                    all_posts[account] = posts
                    
                    # Update checkpoint
                    last_post_id = posts[0].get('id') if posts else None
                    self.update_checkpoint(account, last_post_id, len(posts))
                    
                    logger.info("Gathered posts from account", 
                              account=account, 
                              post_count=len(posts))
                else:
                    logger.warning("No posts found for account", account=account)
                    
            except Exception as e:
                logger.error("Failed to gather posts from account", 
                           account=account, 
                           error=str(e))
        
        return all_posts
    
    @monitor_performance("extract_topics")
    def extract_topics_tfidf(self, posts: List[Dict[str, Any]], 
                            num_topics: int = 3) -> List[TopicCluster]:
        """Extract topics using TF-IDF and clustering"""
        
        if len(posts) < num_topics:
            logger.warning("Not enough posts for topic extraction", 
                         post_count=len(posts), 
                         requested_topics=num_topics)
            num_topics = max(1, len(posts))
        
        # Extract text content
        texts = [post.get('text', '') for post in posts if post.get('text')]
        
        if not texts:
            return []
        
        # TF-IDF vectorization
        vectorizer = TfidfVectorizer(
            max_features=100,
            stop_words='english',
            ngram_range=(1, 2),
            min_df=1,
            max_df=0.8
        )
        
        try:
            tfidf_matrix = vectorizer.fit_transform(texts)
            feature_names = vectorizer.get_feature_names_out()
            
            # K-Means clustering
            n_clusters = min(num_topics, len(texts))
            kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
            cluster_labels = kmeans.fit_predict(tfidf_matrix)
            
            # Extract topics
            topics = []
            for cluster_id in range(n_clusters):
                # Get posts in this cluster
                cluster_posts = [posts[i] for i, label in enumerate(cluster_labels) if label == cluster_id]
                
                if not cluster_posts:
                    continue
                
                # Get top keywords for this cluster
                cluster_center = kmeans.cluster_centers_[cluster_id]
                top_indices = cluster_center.argsort()[-10:][::-1]
                keywords = [feature_names[i] for i in top_indices]
                
                # Calculate engagement
                total_engagement = sum(
                    post.get('likes', 0) + post.get('retweets', 0) + post.get('replies', 0)
                    for post in cluster_posts
                )
                
                # Get representative text (longest post in cluster)
                representative = max(cluster_posts, key=lambda p: len(p.get('text', '')))
                
                # Calculate coherence (simplified - average similarity to center)
                cluster_indices = [i for i, label in enumerate(cluster_labels) if label == cluster_id]
                if cluster_indices:
                    cluster_vectors = tfidf_matrix[cluster_indices]
                    coherence = float(np.mean([
                        np.dot(cluster_vectors[i].toarray()[0], cluster_center) 
                        for i in range(len(cluster_indices))
                    ]))
                else:
                    coherence = 0.0
                
                topic = TopicCluster(
                    topic_id=cluster_id,
                    keywords=keywords,
                    posts=cluster_posts,
                    coherence_score=coherence,
                    total_engagement=total_engagement,
                    representative_text=representative.get('text', '')
                )
                
                topics.append(topic)
            
            # Sort by engagement
            topics.sort(key=lambda t: t.total_engagement, reverse=True)
            
            logger.info("Topics extracted", 
                       num_topics=len(topics),
                       total_posts=len(posts))
            
            return topics
            
        except Exception as e:
            logger.error("Topic extraction failed", error=str(e))
            return []
    
    @monitor_performance("extract_topics_lda")
    def extract_topics_lda(self, posts: List[Dict[str, Any]], 
                          num_topics: int = 3) -> List[TopicCluster]:
        """Extract topics using Latent Dirichlet Allocation"""
        
        if len(posts) < num_topics:
            num_topics = max(1, len(posts))
        
        texts = [post.get('text', '') for post in posts if post.get('text')]
        
        if not texts:
            return []
        
        try:
            # Vectorize
            vectorizer = TfidfVectorizer(
                max_features=100,
                stop_words='english',
                min_df=1,
                max_df=0.8
            )
            
            doc_term_matrix = vectorizer.fit_transform(texts)
            feature_names = vectorizer.get_feature_names_out()
            
            # LDA
            lda = LatentDirichletAllocation(
                n_components=num_topics,
                random_state=42,
                max_iter=20
            )
            
            lda.fit(doc_term_matrix)
            doc_topics = lda.transform(doc_term_matrix)
            
            # Assign each document to its dominant topic
            dominant_topics = doc_topics.argmax(axis=1)
            
            # Extract topics
            topics = []
            for topic_id in range(num_topics):
                # Get top words for this topic
                topic_words = lda.components_[topic_id]
                top_indices = topic_words.argsort()[-10:][::-1]
                keywords = [feature_names[i] for i in top_indices]
                
                # Get posts for this topic
                topic_posts = [posts[i] for i, topic in enumerate(dominant_topics) if topic == topic_id]
                
                if not topic_posts:
                    continue
                
                # Calculate engagement
                total_engagement = sum(
                    post.get('likes', 0) + post.get('retweets', 0)
                    for post in topic_posts
                )
                
                # Representative text
                representative = max(topic_posts, key=lambda p: len(p.get('text', '')))
                
                # Coherence (average topic probability)
                topic_probs = [doc_topics[i, topic_id] for i, t in enumerate(dominant_topics) if t == topic_id]
                coherence = float(np.mean(topic_probs)) if topic_probs else 0.0
                
                topic = TopicCluster(
                    topic_id=topic_id,
                    keywords=keywords,
                    posts=topic_posts,
                    coherence_score=coherence,
                    total_engagement=total_engagement,
                    representative_text=representative.get('text', '')
                )
                
                topics.append(topic)
            
            topics.sort(key=lambda t: t.total_engagement, reverse=True)
            
            logger.info("LDA topics extracted", num_topics=len(topics))
            
            return topics
            
        except Exception as e:
            logger.error("LDA topic extraction failed", error=str(e))
            return []
    
    async def synthesize_topic_thread(self, topic: TopicCluster, 
                                     style: ContentStyle,
                                     platform: Platform) -> List[str]:
        """Create an explanatory thread from a topic cluster"""
        
        # Build comprehensive content from topic
        topic_summary = f"Topic: {', '.join(topic.keywords[:5])}\n\n"
        
        # Add context from multiple posts
        sample_posts = topic.posts[:3]  # Top 3 posts
        for i, post in enumerate(sample_posts, 1):
            topic_summary += f"Perspective {i}: {post.get('text', '')}\n\n"
        
        # Add engagement context
        topic_summary += f"\nThis topic has generated {topic.total_engagement} total engagements "
        topic_summary += f"across {len(topic.posts)} posts."
        
        # Reword into explanatory thread
        reworder = AdvancedReworder()
        request = RewordingRequest(
            original_content=topic_summary,
            target_style=style,
            target_platform=platform,
            split_into_thread=True,
            add_context=True
        )
        
        result = await reworder.reword_content(request)
        
        logger.info("Topic thread synthesized", 
                   topic_id=topic.topic_id,
                   thread_parts=len(result.thread_parts))
        
        return result.thread_parts
    
    @monitor_performance("aggregate_and_synthesize")
    async def aggregate_and_synthesize(self, config: AggregationConfig) -> Dict[str, Any]:
        """Complete aggregation workflow: gather, analyze, synthesize"""
        
        logger.info("Starting aggregation", 
                   accounts=config.accounts,
                   num_topics=config.num_topics)
        
        # Check if aggregation is needed
        accounts_to_process = [
            acc for acc in config.accounts 
            if self.should_aggregate(acc, config.checkpoint_interval_days)
        ]
        
        if not accounts_to_process:
            logger.info("No accounts need aggregation yet")
            return {'status': 'skipped', 'reason': 'checkpoint_interval_not_reached'}
        
        # Gather posts
        posts_by_account = await self.gather_posts_from_accounts(
            accounts_to_process,
            config.posts_per_account
        )
        
        # Flatten all posts
        all_posts = []
        for account, posts in posts_by_account.items():
            for post in posts:
                post['source_account'] = account
                all_posts.append(post)
        
        if len(all_posts) < config.min_posts_for_topic:
            logger.warning("Not enough posts for topic extraction", 
                         post_count=len(all_posts))
            return {'status': 'insufficient_data', 'posts_collected': len(all_posts)}
        
        # Extract topics
        topics = self.extract_topics_tfidf(all_posts, config.num_topics)
        
        if not topics:
            logger.warning("No topics extracted")
            return {'status': 'no_topics', 'posts_collected': len(all_posts)}
        
        # Select top topics
        top_topics = topics[:config.num_topics]
        
        # Synthesize threads for each topic
        synthesized_threads = []
        for topic in top_topics:
            thread = await self.synthesize_topic_thread(
                topic,
                config.target_style,
                config.target_platform
            )
            
            synthesized_threads.append({
                'topic_id': topic.topic_id,
                'keywords': topic.keywords,
                'thread_parts': thread,
                'engagement': topic.total_engagement,
                'post_count': len(topic.posts)
            })
        
        # Update aggregation checkpoints
        for account in accounts_to_process:
            self.update_checkpoint(account, aggregation_done=True)
        
        result = {
            'status': 'success',
            'accounts_processed': len(accounts_to_process),
            'posts_collected': len(all_posts),
            'topics_found': len(topics),
            'threads_created': len(synthesized_threads),
            'threads': synthesized_threads,
            'timestamp': datetime.utcnow().isoformat()
        }
        
        # Auto-post if configured
        if config.auto_post and synthesized_threads:
            post_results = []
            for thread_data in synthesized_threads[:1]:  # Post top topic only
                try:
                    post_result = await thread_poster.post_thread(
                        thread_data['thread_parts'],
                        config.target_platform,
                        delay_between_posts=3.0
                    )
                    post_results.append(post_result)
                    logger.info("Auto-posted thread", topic_id=thread_data['topic_id'])
                except Exception as e:
                    logger.error("Auto-post failed", error=str(e))
            
            result['posted'] = post_results
        
        logger.info("Aggregation completed", 
                   status=result['status'],
                   threads_created=result['threads_created'])
        
        return result


# Scheduled aggregation function
async def scheduled_aggregation(
    accounts: List[str],
    checkpoint_interval_days: int = 2,
    num_topics: int = 3,
    auto_post: bool = False,
    platform: Platform = Platform.TWITTER
) -> Dict[str, Any]:
    """Run scheduled aggregation - designed for cron/cloud scheduler"""
    
    aggregator = ContentAggregator()
    
    config = AggregationConfig(
        accounts=accounts,
        posts_per_account=10,
        checkpoint_interval_days=checkpoint_interval_days,
        num_topics=num_topics,
        target_style=ContentStyle.EXPLANATORY,
        target_platform=platform,
        auto_post=auto_post
    )
    
    try:
        result = await aggregator.aggregate_and_synthesize(config)
        return result
    except Exception as e:
        logger.error("Scheduled aggregation failed", error=str(e))
        return {'status': 'error', 'error': str(e)}


# Export instance
content_aggregator = ContentAggregator()
