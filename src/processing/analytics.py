"""
delPHI Oracle - Analytics Engine
Engagement analytics, trend analysis, and content performance prediction
"""

import asyncio
from typing import List, Dict, Optional, Any, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum
import json
import numpy as np

from ..core.config import config
from ..core.logging import logger, monitor_performance
from ..storage.sqlite_manager import sqlite_manager
from ..processing.text_processor import text_processor
from ..core.production_utils import prod


class TrendDirection(Enum):
    """Trend direction"""
    INCREASING = "increasing"
    DECREASING = "decreasing"
    STABLE = "stable"
    VOLATILE = "volatile"


@dataclass
class EngagementMetrics:
    """Engagement metrics for a period"""
    period_start: datetime
    period_end: datetime
    total_posts: int
    total_likes: int
    total_retweets: int
    total_replies: int
    avg_likes: float
    avg_retweets: float
    avg_replies: float
    median_likes: float
    median_retweets: float
    median_replies: float
    best_post_id: Optional[str]
    best_post_engagement: int
    trend: TrendDirection
    growth_rate: float


@dataclass
class ContentPrediction:
    """Content performance prediction"""
    predicted_score: float  # 0-100
    confidence: float  # 0-1
    predicted_engagement: Dict[str, int]
    factors: Dict[str, Any]
    recommendations: List[str]
    best_time_to_post: Optional[str]
    similar_posts_performance: List[Dict]


class AnalyticsEngine:
    """
    Analytics and insights engine.
    
    Features:
    - Engagement analytics
    - Trend analysis
    - Content performance prediction
    - Best time to post recommendations
    - Audience insights
    - Content recommendations
    """
    
    def __init__(self):
        logger.info("Analytics engine initialized")
    
    @monitor_performance("analytics_engagement")
    def get_engagement_analytics(
        self,
        username: Optional[str] = None,
        source: Optional[str] = None,
        days: int = 30
    ) -> EngagementMetrics:
        """
        Get engagement analytics for a period.
        
        Args:
            username: Filter by username
            source: Filter by source
            days: Number of days to analyze
        
        Returns:
            EngagementMetrics object
        """
        since = datetime.utcnow() - timedelta(days=days)
        
        # Build query
        conditions = ["timestamp >= ?"]
        params = [since.isoformat()]
        
        if username:
            conditions.append("author = ?")
            params.append(username)
        
        if source:
            conditions.append("source = ?")
            params.append(source)
        
        where_clause = " AND ".join(conditions)
        
        # Get posts with metrics
        rows = sqlite_manager.fetch_all(f"""
            SELECT id, metrics
            FROM posts
            WHERE {where_clause}
            ORDER BY timestamp DESC
        """, params)
        
        if not rows:
            return EngagementMetrics(
                period_start=since,
                period_end=datetime.utcnow(),
                total_posts=0,
                total_likes=0,
                total_retweets=0,
                total_replies=0,
                avg_likes=0,
                avg_retweets=0,
                avg_replies=0,
                median_likes=0,
                median_retweets=0,
                median_replies=0,
                best_post_id=None,
                best_post_engagement=0,
                trend=TrendDirection.STABLE,
                growth_rate=0.0
            )
        
        # Extract metrics
        likes = []
        retweets = []
        replies = []
        best_post_id = None
        best_engagement = 0
        
        for row in rows:
            post_id = row[0]
            metrics = json.loads(row[1]) if row[1] else {}
            
            post_likes = metrics.get('likes', 0)
            post_retweets = metrics.get('retweets', 0)
            post_replies = metrics.get('replies', 0)
            
            likes.append(post_likes)
            retweets.append(post_retweets)
            replies.append(post_replies)
            
            total_engagement = post_likes + post_retweets + post_replies
            if total_engagement > best_engagement:
                best_engagement = total_engagement
                best_post_id = post_id
        
        # Calculate trend
        trend, growth_rate = self._calculate_trend(likes)
        
        return EngagementMetrics(
            period_start=since,
            period_end=datetime.utcnow(),
            total_posts=len(rows),
            total_likes=sum(likes),
            total_retweets=sum(retweets),
            total_replies=sum(replies),
            avg_likes=np.mean(likes),
            avg_retweets=np.mean(retweets),
            avg_replies=np.mean(replies),
            median_likes=np.median(likes),
            median_retweets=np.median(retweets),
            median_replies=np.median(replies),
            best_post_id=best_post_id,
            best_post_engagement=best_engagement,
            trend=trend,
            growth_rate=growth_rate
        )
    
    def _calculate_trend(self, values: List[int]) -> Tuple[TrendDirection, float]:
        """Calculate trend direction and growth rate"""
        if len(values) < 2:
            return TrendDirection.STABLE, 0.0
        
        # Split into first half and second half
        mid = len(values) // 2
        first_half_avg = np.mean(values[:mid])
        second_half_avg = np.mean(values[mid:])
        
        if first_half_avg == 0:
            growth_rate = 0.0
        else:
            growth_rate = ((second_half_avg - first_half_avg) / first_half_avg) * 100
        
        # Calculate volatility
        if len(values) >= 4:
            volatility = np.std(values) / np.mean(values) if np.mean(values) > 0 else 0
            
            if volatility > 0.5:
                return TrendDirection.VOLATILE, growth_rate
        
        # Determine trend
        if growth_rate > 10:
            return TrendDirection.INCREASING, growth_rate
        elif growth_rate < -10:
            return TrendDirection.DECREASING, growth_rate
        else:
            return TrendDirection.STABLE, growth_rate
    
    @monitor_performance("analytics_best_times")
    def get_best_posting_times(
        self,
        username: Optional[str] = None,
        days: int = 30
    ) -> List[Dict[str, Any]]:
        """
        Analyze best times to post based on historical engagement.
        
        Args:
            username: Filter by username
            days: Number of days to analyze
        
        Returns:
            List of {hour, day_of_week, avg_engagement}
        """
        since = datetime.utcnow() - timedelta(days=days)
        
        # Build query
        conditions = ["timestamp >= ?"]
        params = [since.isoformat()]
        
        if username:
            conditions.append("author = ?")
            params.append(username)
        
        where_clause = " AND ".join(conditions)
        
        # Get posts with timestamp and metrics
        rows = sqlite_manager.fetch_all(f"""
            SELECT timestamp, metrics
            FROM posts
            WHERE {where_clause}
            ORDER BY timestamp DESC
        """, params)
        
        if not rows:
            return []
        
        # Group by hour and day of week
        hourly_engagement = {}
        daily_engagement = {}
        
        for row in rows:
            timestamp = datetime.fromisoformat(row[0])
            metrics = json.loads(row[1]) if row[1] else {}
            
            engagement = (
                metrics.get('likes', 0) +
                metrics.get('retweets', 0) +
                metrics.get('replies', 0)
            )
            
            hour = timestamp.hour
            day_of_week = timestamp.weekday()
            
            # Hourly
            if hour not in hourly_engagement:
                hourly_engagement[hour] = []
            hourly_engagement[hour].append(engagement)
            
            # Daily
            if day_of_week not in daily_engagement:
                daily_engagement[day_of_week] = []
            daily_engagement[day_of_week].append(engagement)
        
        # Calculate averages
        hourly_avg = [
            {
                "hour": hour,
                "avg_engagement": np.mean(engagements),
                "post_count": len(engagements)
            }
            for hour, engagements in hourly_engagement.items()
        ]
        
        daily_avg = [
            {
                "day_of_week": day,
                "day_name": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][day],
                "avg_engagement": np.mean(engagements),
                "post_count": len(engagements)
            }
            for day, engagements in daily_engagement.items()
        ]
        
        # Sort by engagement
        hourly_avg.sort(key=lambda x: x['avg_engagement'], reverse=True)
        daily_avg.sort(key=lambda x: x['avg_engagement'], reverse=True)
        
        # Combine for best times
        best_times = []
        for hour_data in hourly_avg[:5]:
            for day_data in daily_avg[:3]:
                best_times.append({
                    "hour": hour_data['hour'],
                    "time_formatted": f"{hour_data['hour']:02d}:00",
                    "day_of_week": day_data['day_of_week'],
                    "day_name": day_data['day_name'],
                    "predicted_engagement": (
                        hour_data['avg_engagement'] * 0.6 +
                        day_data['avg_engagement'] * 0.4
                    ),
                    "confidence": min(
                        hour_data['post_count'],
                        day_data['post_count']
                    ) / 10  # Normalize to 0-1
                })
        
        return best_times[:10]
    
    @monitor_performance("analytics_predict_performance")
    def predict_content_performance(
        self,
        content: str,
        username: Optional[str] = None,
        platform: str = "twitter"
    ) -> ContentPrediction:
        """
        Predict content performance before posting.
        
        Args:
            content: Content to predict
            username: User's historical data
            platform: Target platform
        
        Returns:
            ContentPrediction object
        """
        # Analyze content
        analysis = text_processor.process_text(content, include_embedding=False)
        
        # Extract features
        features = self._extract_content_features(content, analysis)
        
        # Get historical data for context
        historical = None
        if username:
            historical = self.get_engagement_analytics(username=username, days=30)
        
        # Calculate prediction score (0-100)
        score = 50.0  # Base score
        factors = {}
        recommendations = []
        
        # Length factor
        word_count = features['word_count']
        if platform == "twitter":
            if 20 <= word_count <= 50:
                score += 15
                factors['length'] = "optimal"
            elif word_count > 60:
                score -= 10
                factors['length'] = "too_long"
                recommendations.append("Consider shortening - shorter posts perform better")
            else:
                factors['length'] = "too_short"
                recommendations.append("Add more context - 20-50 words is optimal")
        else:
            factors['length'] = "acceptable"
        
        # Sentiment factor
        sentiment = analysis.sentiment['compound']
        if sentiment > 0.5:
            score += 15
            factors['sentiment'] = "very_positive"
        elif sentiment > 0.2:
            score += 10
            factors['sentiment'] = "positive"
        elif sentiment < -0.2:
            score -= 5
            factors['sentiment'] = "negative"
            recommendations.append("Positive sentiment tends to perform better")
        else:
            factors['sentiment'] = "neutral"
        
        # Hashtag factor
        hashtag_count = content.count('#')
        if 1 <= hashtag_count <= 3:
            score += 10
            factors['hashtags'] = "optimal"
        elif hashtag_count == 0:
            score -= 5
            factors['hashtags'] = "none"
            recommendations.append("Add 1-3 relevant hashtags for discoverability")
        else:
            score -= 5
            factors['hashtags'] = "too_many"
            recommendations.append("Too many hashtags - reduce to 1-3")
        
        # Question factor (drives engagement)
        if '?' in content:
            score += 5
            factors['is_question'] = True
            recommendations.append("Questions drive engagement - good!")
        else:
            factors['is_question'] = False
        
        # Mention factor
        if '@' in content:
            score += 5
            factors['has_mentions'] = True
        else:
            factors['has_mentions'] = False
        
        # Media factor (would need to check if media attached)
        factors['has_media'] = False  # Assume no media for text-only
        
        # Historical adjustment
        if historical and historical.total_posts > 0:
            if historical.trend == TrendDirection.INCREASING:
                score += 5
                factors['historical_trend'] = "positive"
            elif historical.trend == TrendDirection.DECREASING:
                score -= 5
                factors['historical_trend'] = "negative"
        
        # Normalize score
        score = max(0, min(100, score))
        
        # Find similar posts
        similar_posts = self._find_similar_posts(content, username, limit=5)
        
        # Get best time to post
        best_times = self.get_best_posting_times(username, days=30)
        best_time = best_times[0] if best_times else None
        
        # Calculate confidence
        confidence = 0.5  # Base confidence
        if historical and historical.total_posts > 10:
            confidence += 0.2
        if len(similar_posts) > 3:
            confidence += 0.2
        confidence = min(1.0, confidence)
        
        # Predict engagement
        predicted_engagement = {
            "likes": int(score * 2),
            "retweets": int(score * 0.8),
            "replies": int(score * 0.5)
        }
        
        return ContentPrediction(
            predicted_score=score,
            confidence=confidence,
            predicted_engagement=predicted_engagement,
            factors=factors,
            recommendations=recommendations,
            best_time_to_post=best_time['time_formatted'] if best_time else None,
            similar_posts_performance=similar_posts
        )
    
    def _extract_content_features(self, content: str, analysis) -> Dict:
        """Extract features from content for prediction"""
        return {
            'word_count': analysis.text_stats['word_count'],
            'char_count': analysis.text_stats['char_count'],
            'sentence_count': analysis.text_stats['sentence_count'],
            'sentiment': analysis.sentiment['compound'],
            'hashtag_count': content.count('#'),
            'mention_count': content.count('@'),
            'is_question': '?' in content,
            'has_url': 'http' in content.lower(),
            'readability': analysis.readability_score
        }
    
    def _find_similar_posts(
        self,
        content: str,
        username: Optional[str] = None,
        limit: int = 5
    ) -> List[Dict]:
        """Find similar historical posts"""
        # Get content embedding
        embedding = text_processor.get_embedding(content)
        
        # Get recent posts
        conditions = ["1=1"]
        params = []
        
        if username:
            conditions.append("author = ?")
            params.append(username)
        
        where_clause = " AND ".join(conditions)
        
        rows = sqlite_manager.fetch_all(f"""
            SELECT id, content, metrics, timestamp
            FROM posts
            WHERE {where_clause}
            ORDER BY timestamp DESC
            LIMIT 100
        """, params)
        
        if not rows:
            return []
        
        # Calculate similarity with each post
        similar = []
        for row in rows:
            post_content = row[1]
            post_embedding = text_processor.get_embedding(post_content)
            
            # Cosine similarity
            similarity = np.dot(embedding, post_embedding) / (
                np.linalg.norm(embedding) * np.linalg.norm(post_embedding)
            )
            
            if similarity > 0.7:  # High similarity threshold
                metrics = json.loads(row[2]) if row[2] else {}
                similar.append({
                    'post_id': row[0],
                    'similarity': float(similarity),
                    'engagement': metrics.get('likes', 0) + metrics.get('retweets', 0),
                    'content': post_content[:100] + "..." if len(post_content) > 100 else post_content
                })
        
        # Sort by similarity
        similar.sort(key=lambda x: x['similarity'], reverse=True)
        
        return similar[:limit]
    
    @monitor_performance("analytics_audience_insights")
    def get_audience_insights(
        self,
        username: Optional[str] = None,
        days: int = 30
    ) -> Dict[str, Any]:
        """Get audience insights and demographics"""
        # This would require more detailed user data
        # For now, return basic engagement patterns
        
        engagement = self.get_engagement_analytics(username=username, days=days)
        best_times = self.get_best_posting_times(username=username, days=days)
        
        # Infer audience activity patterns
        if best_times:
            peak_hour = best_times[0]['hour']
            
            if 6 <= peak_hour <= 9:
                activity_pattern = "morning_commute"
            elif 12 <= peak_hour <= 14:
                activity_pattern = "lunch_break"
            elif 18 <= peak_hour <= 21:
                activity_pattern = "evening_leisure"
            else:
                activity_pattern = "mixed"
        else:
            activity_pattern = "unknown"
        
        return {
            "engagement_trend": engagement.trend.value,
            "growth_rate": engagement.growth_rate,
            "avg_engagement_rate": prod.safe_divide(
                engagement.avg_likes + engagement.avg_retweets + engagement.avg_replies,
                engagement.total_posts
            ) if engagement.total_posts > 0 else 0.0,
            "peak_activity_hour": best_times[0]['hour'] if best_times else None,
            "activity_pattern": activity_pattern,
            "best_posting_days": [d['day_name'] for d in best_times[:3]] if best_times else []
        }
    
    @monitor_performance("analytics_content_recommendations")
    def get_content_recommendations(
        self,
        username: Optional[str] = None,
        days: int = 30
    ) -> List[Dict[str, Any]]:
        """Get content recommendations based on historical performance"""
        recommendations = []
        
        # Get best performing content types
        best_times = self.get_best_posting_times(username=username, days=days)
        
        if best_times:
            recommendations.append({
                "type": "timing",
                "priority": "high",
                "recommendation": f"Post around {best_times[0]['hour']:02d}:00 for maximum engagement",
                "impact": "10-20% engagement increase"
            })
        
        if best_times and len(best_times) > 0:
            recommendations.append({
                "type": "day",
                "priority": "medium",
                "recommendation": f"{best_times[0]['day_name']} is your best performing day",
                "impact": "5-15% engagement increase"
            })
        
        # Get engagement trend
        engagement = self.get_engagement_analytics(username=username, days=days)
        
        if engagement.trend == TrendDirection.DECREASING:
            recommendations.append({
                "type": "trend",
                "priority": "high",
                "recommendation": "Your engagement is declining - try varying your content",
                "impact": "Reverse negative trend"
            })
        
        # General recommendations
        recommendations.append({
            "type": "consistency",
            "priority": "medium",
            "recommendation": "Post consistently at similar times for better algorithm performance",
            "impact": "Long-term growth"
        })
        
        return recommendations
    
    def get_dashboard_data(
        self,
        username: Optional[str] = None,
        days: int = 30
    ) -> Dict[str, Any]:
        """Get comprehensive dashboard data"""
        engagement = self.get_engagement_analytics(username=username, days=days)
        best_times = self.get_best_posting_times(username=username, days=days)
        insights = self.get_audience_insights(username=username, days=days)
        recommendations = self.get_content_recommendations(username=username, days=days)
        
        return {
            "period": {
                "days": days,
                "start": engagement.period_start.isoformat(),
                "end": engagement.period_end.isoformat()
            },
            "engagement": {
                "total_posts": engagement.total_posts,
                "total_likes": engagement.total_likes,
                "total_retweets": engagement.total_retweets,
                "total_replies": engagement.total_replies,
                "avg_per_post": {
                    "likes": engagement.avg_likes,
                    "retweets": engagement.avg_retweets,
                    "replies": engagement.avg_replies
                }
            },
            "trend": {
                "direction": engagement.trend.value,
                "growth_rate": engagement.growth_rate
            },
            "audience": insights,
            "best_times": best_times[:5],
            "recommendations": recommendations
        }


# Global analytics engine instance
analytics_engine = AnalyticsEngine()


# Convenience functions
def get_engagement_metrics(**kwargs) -> EngagementMetrics:
    """Get engagement metrics"""
    return analytics_engine.get_engagement_analytics(**kwargs)


def get_best_times_to_post(**kwargs) -> List[Dict]:
    """Get best posting times"""
    return analytics_engine.get_best_posting_times(**kwargs)


def predict_performance(content: str, **kwargs) -> ContentPrediction:
    """Predict content performance"""
    return analytics_engine.predict_content_performance(content, **kwargs)


def get_dashboard_data(**kwargs) -> Dict:
    """Get dashboard data"""
    return analytics_engine.get_dashboard_data(**kwargs)


# Initialize on module load
logger.info("Analytics engine module loaded")
