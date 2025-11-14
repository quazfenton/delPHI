"""
delPHI Oracle - Query Parser
Parses natural language queries into structured search parameters
"""

import re
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum

from ..core.logging import logger


class QueryType(Enum):
    """Types of queries"""
    SEARCH = "search"
    PROFILE = "profile"
    TOPIC = "topic"
    TEMPORAL = "temporal"
    SENTIMENT = "sentiment"


@dataclass
class ParsedQuery:
    """Parsed query structure"""
    query_type: QueryType
    keywords: List[str]
    accounts: List[str]
    temporal: Dict[str, Any]
    sentiment: Optional[str]
    platform: Optional[str]
    filters: Dict[str, Any]
    raw_query: str


class QueryParser:
    """Parses natural language queries"""
    
    def __init__(self):
        self.temporal_patterns = {
            r'last (\d+) (hour|day|week|month)s?': self._parse_relative_time,
            r'today': lambda: {'since': (datetime.now() - timedelta(days=1)).isoformat()},
            r'yesterday': lambda: {
                'since': (datetime.now() - timedelta(days=2)).isoformat(),
                'until': (datetime.now() - timedelta(days=1)).isoformat()
            },
            r'this week': lambda: {'since': (datetime.now() - timedelta(weeks=1)).isoformat()},
            r'this month': lambda: {'since': (datetime.now() - timedelta(days=30)).isoformat()}
        }
        
        self.sentiment_keywords = {
            'positive': ['happy', 'good', 'great', 'excellent', 'bullish', 'optimistic', 'positive'],
            'negative': ['sad', 'bad', 'terrible', 'bearish', 'pessimistic', 'negative', 'angry'],
            'neutral': ['neutral', 'objective', 'factual']
        }
    
    def _parse_relative_time(self, match: re.Match) -> Dict[str, str]:
        """Parse relative time expressions"""
        amount = int(match.group(1))
        unit = match.group(2)
        
        if unit == 'hour':
            delta = timedelta(hours=amount)
        elif unit == 'day':
            delta = timedelta(days=amount)
        elif unit == 'week':
            delta = timedelta(weeks=amount)
        elif unit == 'month':
            delta = timedelta(days=amount * 30)
        else:
            delta = timedelta(days=1)
        
        return {'since': (datetime.now() - delta).isoformat()}
    
    def _extract_accounts(self, query: str) -> List[str]:
        """Extract @mentions as accounts"""
        return re.findall(r'@(\w+)', query)
    
    def _extract_hashtags(self, query: str) -> List[str]:
        """Extract #hashtags"""
        return re.findall(r'#(\w+)', query)
    
    def _extract_temporal(self, query: str) -> Dict[str, Any]:
        """Extract temporal constraints"""
        query_lower = query.lower()
        
        for pattern, handler in self.temporal_patterns.items():
            match = re.search(pattern, query_lower)
            if match:
                if callable(handler):
                    if match.groups():
                        return handler(match)
                    else:
                        return handler()
        
        return {}
    
    def _extract_sentiment(self, query: str) -> Optional[str]:
        """Extract sentiment from query"""
        query_lower = query.lower()
        
        for sentiment, keywords in self.sentiment_keywords.items():
            if any(keyword in query_lower for keyword in keywords):
                return sentiment
        
        return None
    
    def _extract_platform(self, query: str) -> Optional[str]:
        """Extract platform mentions"""
        query_lower = query.lower()
        
        platforms = ['twitter', 'mastodon', 'reddit', 'lemmy']
        for platform in platforms:
            if platform in query_lower:
                return platform
        
        return None
    
    def _extract_keywords(self, query: str) -> List[str]:
        """Extract main keywords (remove stop words and special syntax)"""
        # Remove @mentions and #hashtags
        cleaned = re.sub(r'[@#]\w+', '', query)
        
        # Remove temporal expressions
        for pattern in self.temporal_patterns.keys():
            cleaned = re.sub(pattern, '', cleaned, flags=re.IGNORECASE)
        
        # Remove sentiment keywords
        for keywords in self.sentiment_keywords.values():
            for keyword in keywords:
                cleaned = re.sub(rf'\b{keyword}\b', '', cleaned, flags=re.IGNORECASE)
        
        # Remove platform names
        for platform in ['twitter', 'mastodon', 'reddit', 'lemmy']:
            cleaned = re.sub(rf'\b{platform}\b', '', cleaned, flags=re.IGNORECASE)
        
        # Split and filter
        words = cleaned.split()
        
        # Simple stop words
        stop_words = {'the', 'a', 'an', 'in', 'on', 'at', 'to', 'for', 'of', 'from', 'by', 'with', 'about', 'as', 'is', 'was', 'are', 'were'}
        
        keywords = [w.strip('.,!?;:') for w in words if w.lower() not in stop_words and len(w) > 2]
        
        return keywords
    
    def _determine_query_type(self, query: str, accounts: List[str], 
                             temporal: Dict, sentiment: Optional[str]) -> QueryType:
        """Determine the primary query type"""
        if accounts:
            return QueryType.PROFILE
        elif temporal:
            return QueryType.TEMPORAL
        elif sentiment:
            return QueryType.SENTIMENT
        elif any(word in query.lower() for word in ['topic', 'about', 'discuss']):
            return QueryType.TOPIC
        else:
            return QueryType.SEARCH
    
    def parse(self, query: str) -> ParsedQuery:
        """Parse a natural language query"""
        
        # Extract components
        accounts = self._extract_accounts(query)
        hashtags = self._extract_hashtags(query)
        temporal = self._extract_temporal(query)
        sentiment = self._extract_sentiment(query)
        platform = self._extract_platform(query)
        keywords = self._extract_keywords(query)
        
        # Add hashtags to keywords
        keywords.extend(hashtags)
        
        # Determine query type
        query_type = self._determine_query_type(query, accounts, temporal, sentiment)
        
        # Build filters
        filters = {}
        if hashtags:
            filters['hashtags'] = hashtags
        
        # Extract engagement filters
        engagement_match = re.search(r'(\d+)\+?\s*(likes|retweets|replies)', query.lower())
        if engagement_match:
            filters['min_engagement'] = {
                'type': engagement_match.group(2),
                'count': int(engagement_match.group(1))
            }
        
        parsed = ParsedQuery(
            query_type=query_type,
            keywords=keywords,
            accounts=accounts,
            temporal=temporal,
            sentiment=sentiment,
            platform=platform,
            filters=filters,
            raw_query=query
        )
        
        logger.debug("Query parsed", 
                    query_type=query_type.value,
                    keywords=keywords,
                    accounts=accounts)
        
        return parsed
    
    def to_search_params(self, parsed: ParsedQuery) -> Dict[str, Any]:
        """Convert parsed query to search parameters"""
        params = {
            'q': ' '.join(parsed.keywords) if parsed.keywords else parsed.raw_query
        }
        
        if parsed.temporal:
            params.update(parsed.temporal)
        
        if parsed.sentiment:
            params['sentiment'] = parsed.sentiment
        
        if parsed.platform:
            params['platform'] = parsed.platform
        
        if parsed.accounts:
            params['accounts'] = parsed.accounts
        
        if parsed.filters:
            params['filters'] = parsed.filters
        
        return params


# Example queries and their parsing
EXAMPLE_QUERIES = [
    "AI ethics discussions from @elonmusk last week",
    "positive sentiment about crypto today",
    "posts with 100+ likes about climate change",
    "what did @naval say about startups this month",
    "#bitcoin bearish sentiment yesterday",
    "trending topics on mastodon last 3 days"
]


# Export instance
query_parser = QueryParser()
