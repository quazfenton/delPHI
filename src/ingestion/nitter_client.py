"""
delPHI Oracle - Advanced Nitter Client
Provides robust Nitter API access with failover, rate limiting, and session management
"""

import httpx
import asyncio
import random
import time
from typing import List, Dict, Optional, Any, Tuple
from urllib.parse import quote, urljoin
from datetime import datetime, timedelta
import json
import hashlib
from dataclasses import dataclass, field

from ..core.config import config, get_nitter_instances
from ..core.logging import logger, monitor_performance, retry_with_backoff, DelPHIError, RateLimitError, IngestionError

@dataclass
class NitterInstance:
    """Represents a Nitter instance with health and performance metrics"""
    url: str
    latency: float = 0.0
    uptime: float = 1.0
    rate_limit_remaining: int = 60
    rate_limit_reset: datetime = field(default_factory=datetime.utcnow)
    last_error: Optional[str] = None
    consecutive_failures: int = 0
    trust_score: float = 1.0
    auth_token: Optional[str] = None
    
    def update_metrics(self, success: bool, latency: float, error: Optional[str] = None):
        """Update instance metrics based on request result"""
        # Update latency with exponential moving average
        self.latency = 0.9 * self.latency + 0.1 * latency
        
        # Update uptime
        self.uptime = 0.99 * self.uptime + 0.01 * (1 if success else 0)
        
        # Update failure tracking
        if success:
            self.consecutive_failures = 0
            self.last_error = None
        else:
            self.consecutive_failures += 1
            self.last_error = error
        
        # Calculate trust score
        failure_penalty = min(self.consecutive_failures * 0.1, 0.5)
        latency_penalty = min(self.latency / 10.0, 0.3)
        self.trust_score = max(0.1, self.uptime - failure_penalty - latency_penalty)
    
    def update_rate_limit(self, remaining: int, reset_time: Optional[datetime] = None):
        """Update rate limit information"""
        self.rate_limit_remaining = remaining
        if reset_time:
            self.rate_limit_reset = reset_time
        elif remaining == 0:
            self.rate_limit_reset = datetime.utcnow() + timedelta(minutes=1)
    
    def is_available(self) -> bool:
        """Check if instance is available for requests"""
        if self.consecutive_failures >= 5:
            return False
        if self.rate_limit_remaining <= 0 and datetime.utcnow() < self.rate_limit_reset:
            return False
        return True
    
    def get_headers(self) -> Dict[str, str]:
        """Get headers for requests including auth if available"""
        headers = {
            "User-Agent": "delPHI-Oracle/5.0 (Advanced Information Aggregator)",
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9"
        }
        
        if self.auth_token:
            headers["Cookie"] = f"auth_token={self.auth_token}"
        
        return headers

class NitterInstanceManager:
    """Manages multiple Nitter instances with intelligent routing"""
    
    def __init__(self):
        self.instances = {}
        self.last_health_check = datetime.min
        self.health_check_interval = timedelta(minutes=5)
        self._initialize_instances()
    
    def _initialize_instances(self):
        """Initialize Nitter instances from configuration"""
        for url in get_nitter_instances():
            self.instances[url] = NitterInstance(url=url)
        
        # Add auth tokens for self-hosted instances
        if config.nitter.self_hosted["enabled"] and config.nitter.self_hosted["auth_tokens"]:
            self_hosted_url = config.nitter.self_hosted["url"]
            if self_hosted_url in self.instances:
                tokens = config.nitter.self_hosted["auth_tokens"]
                if tokens:
                    self.instances[self_hosted_url].auth_token = tokens[0]
    
    async def get_best_instance(self) -> NitterInstance:
        """Get the best available instance based on trust score and availability"""
        await self._health_check_if_needed()
        
        available_instances = [inst for inst in self.instances.values() if inst.is_available()]
        
        if not available_instances:
            # If no instances available, try the least bad one
            available_instances = list(self.instances.values())
            if not available_instances:
                raise IngestionError("No Nitter instances available")
        
        # Sort by trust score and select best
        available_instances.sort(key=lambda x: x.trust_score, reverse=True)
        return available_instances[0]
    
    async def _health_check_if_needed(self):
        """Perform health check if needed"""
        if datetime.utcnow() - self.last_health_check > self.health_check_interval:
            await self._perform_health_check()
            self.last_health_check = datetime.utcnow()
    
    async def _perform_health_check(self):
        """Check health of all instances"""
        tasks = []
        for instance in self.instances.values():
            tasks.append(self._check_instance_health(instance))
        
        await asyncio.gather(*tasks, return_exceptions=True)
    
    async def _check_instance_health(self, instance: NitterInstance):
        """Check health of a single instance using RSS feed (NOT fake API)"""
        start_time = time.time()
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                # Use RSS feed for health check - this is the REAL Nitter endpoint
                # Nitter does NOT have /api/v1/* endpoints
                response = await client.get(
                    f"{instance.url}/twitter/rss",
                    headers=instance.get_headers()
                )
                latency = time.time() - start_time

                # Check if response contains RSS feed
                if response.status_code == 200 and 'rss' in response.text.lower():
                    instance.update_metrics(True, latency)
                    logger.debug("Instance health check passed via RSS",
                               instance=instance.url,
                               latency=latency)
                else:
                    instance.update_metrics(False, latency, f"Status {response.status_code}")
                    logger.warning(f"Instance health check failed: {instance.url}")
                               trust_score=instance.trust_score)
                else:
                    instance.update_metrics(False, latency, f"HTTP {response.status_code}")
        except Exception as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, str(e))
            logger.debug("Instance health check failed", 
                       instance=instance.url, 
                       error=str(e),
                       trust_score=instance.trust_score)

class AdvancedNitterClient:
    """Advanced Nitter client with intelligent routing and caching"""
    
    def __init__(self):
        self.instance_manager = NitterInstanceManager()
        self.cache = {}
        self.cache_ttl = timedelta(minutes=5)
        
    def _get_cache_key(self, endpoint: str, params: Dict) -> str:
        """Generate cache key for request"""
        key_data = f"{endpoint}:{json.dumps(params, sort_keys=True)}"
        return hashlib.md5(key_data.encode()).hexdigest()
    
    def _get_cached_response(self, cache_key: str) -> Optional[Dict]:
        """Get cached response if still valid"""
        if cache_key in self.cache:
            cached_data, timestamp = self.cache[cache_key]
            if datetime.utcnow() - timestamp < self.cache_ttl:
                return cached_data
            else:
                del self.cache[cache_key]
        return None
    
    def _cache_response(self, cache_key: str, data: Dict):
        """Cache response data"""
        self.cache[cache_key] = (data, datetime.utcnow())
        
        # Clean old cache entries (simple LRU)
        if len(self.cache) > 1000:
            oldest_key = min(self.cache.keys(), key=lambda k: self.cache[k][1])
            del self.cache[oldest_key]
    
    @monitor_performance("nitter_request")
    @retry_with_backoff(max_attempts=3)
    async def _make_request(self, endpoint: str, params: Optional[Dict] = None) -> Dict:
        """Make request to Nitter API with failover"""
        params = params or {}
        cache_key = self._get_cache_key(endpoint, params)
        
        # Check cache first
        cached_response = self._get_cached_response(cache_key)
        if cached_response:
            logger.debug("Cache hit", endpoint=endpoint, params=params)
            return cached_response
        
        instance = await self.instance_manager.get_best_instance()
        url = f"{instance.url}/api/v1{endpoint}"
        
        start_time = time.time()
        
        try:
            async with httpx.AsyncClient(timeout=config.nitter.timeout) as client:
                response = await client.get(
                    url,
                    params=params,
                    headers=instance.get_headers()
                )
                
                latency = time.time() - start_time
                
                # Handle rate limiting
                if response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", 60))
                    instance.update_rate_limit(0, datetime.utcnow() + timedelta(seconds=retry_after))
                    raise RateLimitError(f"Rate limit exceeded for {instance.url}", retry_after)
                
                # Handle other errors
                if response.status_code == 404:
                    instance.update_metrics(True, latency)  # Not an instance error
                    return {}
                
                if response.status_code != 200:
                    error_msg = f"HTTP {response.status_code}: {response.text[:200]}"
                    instance.update_metrics(False, latency, error_msg)
                    raise IngestionError(error_msg)
                
                # Success
                data = response.json()
                instance.update_metrics(True, latency)
                
                # Update rate limit info
                remaining = int(response.headers.get("X-RateLimit-Remaining", instance.rate_limit_remaining - 1))
                instance.update_rate_limit(remaining)
                
                # Cache successful response
                self._cache_response(cache_key, data)
                
                logger.debug("Nitter request successful", 
                           instance=instance.url,
                           endpoint=endpoint,
                           latency=latency,
                           cache_key=cache_key)
                
                return data
                
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            latency = time.time() - start_time
            instance.update_metrics(False, latency, str(e))
            raise IngestionError(f"Connection error to {instance.url}: {str(e)}")
    
    async def search(self, query: str, since: Optional[str] = None, until: Optional[str] = None, 
                    count: int = 20, result_type: str = "mixed") -> List[Dict]:
        """Search for posts"""
        params = {
            "q": query,
            "count": min(count, 100),  # Limit to prevent abuse
            "f": result_type
        }
        
        if since:
            params["since"] = since
        if until:
            params["until"] = until
        
        try:
            data = await self._make_request("/search", params)
            posts = data if isinstance(data, list) else data.get("posts", [])
            
            logger.info("Search completed", 
                       query=query,
                       result_count=len(posts),
                       since=since,
                       until=until)
            
            return posts
        except Exception as e:
            logger.error("Search failed", query=query, error=str(e))
            raise
    
    async def get_user_posts(self, username: str, count: int = 20, 
                           include_replies: bool = False) -> List[Dict]:
        """Get posts from a specific user"""
        endpoint = f"/users/{quote(username)}/posts"
        params = {
            "count": min(count, 100),
            "include_replies": include_replies
        }
        
        try:
            data = await self._make_request(endpoint, params)
            posts = data if isinstance(data, list) else data.get("posts", [])
            
            logger.info("User posts retrieved", 
                       username=username,
                       post_count=len(posts),
                       include_replies=include_replies)
            
            return posts
        except Exception as e:
            logger.error("Failed to get user posts", username=username, error=str(e))
            raise
    
    async def get_user_profile(self, username: str) -> Dict:
        """Get user profile information"""
        endpoint = f"/users/{quote(username)}"
        
        try:
            profile = await self._make_request(endpoint)
            
            logger.info("User profile retrieved", 
                       username=username,
                       has_profile=bool(profile))
            
            return profile
        except Exception as e:
            logger.error("Failed to get user profile", username=username, error=str(e))
            raise
    
    async def get_post_details(self, post_id: str) -> Dict:
        """Get detailed information about a specific post"""
        endpoint = f"/posts/{quote(post_id)}"
        
        try:
            post_data = await self._make_request(endpoint)
            
            logger.info("Post details retrieved", 
                       post_id=post_id,
                       has_data=bool(post_data))
            
            return post_data
        except Exception as e:
            logger.error("Failed to get post details", post_id=post_id, error=str(e))
            raise
    
    async def get_user_followers(self, username: str, cursor: Optional[str] = None) -> Dict:
        """Get user followers (paginated)"""
        endpoint = f"/users/{quote(username)}/followers"
        params = {}
        
        if cursor:
            params["cursor"] = cursor
        
        try:
            data = await self._make_request(endpoint, params)
            
            followers = data.get("users", []) if isinstance(data, dict) else []
            next_cursor = data.get("next_cursor") if isinstance(data, dict) else None
            
            logger.info("User followers retrieved", 
                       username=username,
                       follower_count=len(followers),
                       has_next=bool(next_cursor))
            
            return {
                "followers": followers,
                "next_cursor": next_cursor
            }
        except Exception as e:
            logger.error("Failed to get user followers", username=username, error=str(e))
            raise
    
    async def close(self):
        """Clean up resources"""
        # Clear cache
        self.cache.clear()
        logger.info("Nitter client closed")

# Global client instance
nitter_client = AdvancedNitterClient()
