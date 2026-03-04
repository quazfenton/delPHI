"""
delPHI Oracle - Redis Cache Manager
Provides high-performance caching and rate limiting using Redis
"""

import redis
import json
import pickle
from typing import Any, Optional, List, Dict, Union
from datetime import datetime, timedelta
import hashlib
import asyncio
from functools import wraps

from ..core.config import config
from ..core.logging import logger, monitor_performance, StorageError

class RedisManager:
    """Manages Redis operations for caching and rate limiting"""

    def __init__(self, redis_url: Optional[str] = None):
        self.redis_url = redis_url or config.storage.redis["url"]
        self.default_ttl = config.storage.redis["ttl"]
        self._client = None
        self._connected = False
        # Don't connect on init - use lazy connection
        # self._connect()

    def _connect(self):
        """Establish Redis connection (lazy initialization)"""
        if self._connected and self._client:
            return
        
        try:
            self._client = redis.from_url(
                self.redis_url,
                decode_responses=True,
                socket_timeout=5,
                socket_connect_timeout=5,
                retry_on_timeout=True
            )
            # Test connection
            self._client.ping()
            logger.info("Redis connection established", url=self.redis_url)
            self._connected = True
        except Exception as e:
            logger.warning("Redis connection failed - caching disabled", error=str(e))
            self._connected = False
            self._client = None

    @property
    def client(self):
        """Get Redis client with lazy connection"""
        if not self._client:
            self._connect()
        return self._client
    
    @property
    def is_available(self) -> bool:
        """Check if Redis is available"""
        if not self._client:
            self._connect()
        return self._connected and self._client is not None
    
    def _generate_key(self, prefix: str, *args) -> str:
        """Generate Redis key with consistent format"""
        key_parts = [str(arg) for arg in args if arg is not None]
        key_suffix = ":".join(key_parts)
        return f"delPHI:{prefix}:{key_suffix}"
    
    def _serialize_value(self, value: Any) -> str:
        """Serialize value for Redis storage"""
        if isinstance(value, (str, int, float)):
            return str(value)
        else:
            return json.dumps(value, default=str)
    
    def _deserialize_value(self, value: str, value_type: type = None) -> Any:
        """Deserialize value from Redis"""
        if value is None:
            return None
        
        if value_type == str:
            return value
        elif value_type == int:
            return int(value)
        elif value_type == float:
            return float(value)
        else:
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
    
    @monitor_performance("redis_set")
    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> bool:
        """Set value in Redis with optional TTL"""
        try:
            redis_key = self._generate_key("cache", key)
            serialized_value = self._serialize_value(value)
            
            if ttl is None:
                ttl = self.default_ttl
            
            result = self.client.setex(redis_key, ttl, serialized_value)
            
            logger.debug("Redis set operation", 
                        key=key, 
                        ttl=ttl,
                        value_size=len(serialized_value))
            
            return result
        except Exception as e:
            logger.error("Redis set failed", key=key, error=str(e))
            return False
    
    @monitor_performance("redis_get")
    def get(self, key: str, value_type: type = None) -> Any:
        """Get value from Redis"""
        try:
            redis_key = self._generate_key("cache", key)
            value = self.client.get(redis_key)
            
            if value is None:
                logger.debug("Redis cache miss", key=key)
                return None
            
            logger.debug("Redis cache hit", key=key)
            return self._deserialize_value(value, value_type)
            
        except Exception as e:
            logger.error("Redis get failed", key=key, error=str(e))
            return None
    
    def delete(self, key: str) -> bool:
        """Delete key from Redis"""
        try:
            redis_key = self._generate_key("cache", key)
            result = self.client.delete(redis_key)
            logger.debug("Redis delete operation", key=key, deleted=bool(result))
            return bool(result)
        except Exception as e:
            logger.error("Redis delete failed", key=key, error=str(e))
            return False
    
    def exists(self, key: str) -> bool:
        """Check if key exists in Redis"""
        try:
            redis_key = self._generate_key("cache", key)
            return bool(self.client.exists(redis_key))
        except Exception as e:
            logger.error("Redis exists check failed", key=key, error=str(e))
            return False
    
    def set_hash(self, hash_key: str, field: str, value: Any, ttl: Optional[int] = None) -> bool:
        """Set field in Redis hash"""
        try:
            redis_key = self._generate_key("hash", hash_key)
            serialized_value = self._serialize_value(value)
            
            result = self.client.hset(redis_key, field, serialized_value)
            
            if ttl:
                self.client.expire(redis_key, ttl)
            
            logger.debug("Redis hash set operation", 
                        hash_key=hash_key, 
                        field=field,
                        ttl=ttl)
            
            return bool(result)
        except Exception as e:
            logger.error("Redis hash set failed", 
                        hash_key=hash_key, 
                        field=field, 
                        error=str(e))
            return False
    
    def get_hash(self, hash_key: str, field: str, value_type: type = None) -> Any:
        """Get field from Redis hash"""
        try:
            redis_key = self._generate_key("hash", hash_key)
            value = self.client.hget(redis_key, field)
            
            if value is None:
                return None
            
            return self._deserialize_value(value, value_type)
            
        except Exception as e:
            logger.error("Redis hash get failed", 
                        hash_key=hash_key, 
                        field=field, 
                        error=str(e))
            return None
    
    def get_all_hash(self, hash_key: str) -> Dict:
        """Get all fields from Redis hash"""
        try:
            redis_key = self._generate_key("hash", hash_key)
            hash_data = self.client.hgetall(redis_key)
            
            # Deserialize all values
            result = {}
            for field, value in hash_data.items():
                result[field] = self._deserialize_value(value)
            
            return result
            
        except Exception as e:
            logger.error("Redis hash get all failed", hash_key=hash_key, error=str(e))
            return {}
    
    def increment(self, key: str, amount: int = 1) -> int:
        """Increment counter in Redis"""
        try:
            redis_key = self._generate_key("counter", key)
            result = self.client.incrby(redis_key, amount)
            logger.debug("Redis increment operation", key=key, amount=amount, new_value=result)
            return result
        except Exception as e:
            logger.error("Redis increment failed", key=key, error=str(e))
            return 0
    
    def set_with_expiry(self, key: str, value: Any, expire_at: datetime) -> bool:
        """Set value with specific expiry time"""
        try:
            redis_key = self._generate_key("cache", key)
            serialized_value = self._serialize_value(value)
            
            # Set value
            self.client.set(redis_key, serialized_value)
            
            # Set expiry
            self.client.expireat(redis_key, int(expire_at.timestamp()))
            
            logger.debug("Redis set with expiry", key=key, expire_at=expire_at)
            return True
            
        except Exception as e:
            logger.error("Redis set with expiry failed", key=key, error=str(e))
            return False
    
    # Rate Limiting Functions
    def check_rate_limit(self, identifier: str, limit: int, window_seconds: int) -> Dict:
        """Check if rate limit is exceeded using sliding window"""
        try:
            redis_key = self._generate_key("rate_limit", identifier)
            current_time = datetime.utcnow().timestamp()
            window_start = current_time - window_seconds
            
            # Remove old entries
            self.client.zremrangebyscore(redis_key, 0, window_start)
            
            # Count current requests
            current_count = self.client.zcard(redis_key)
            
            if current_count >= limit:
                # Get oldest entry to calculate reset time
                oldest_entries = self.client.zrange(redis_key, 0, 0, withscores=True)
                reset_time = None
                if oldest_entries:
                    reset_time = datetime.fromtimestamp(oldest_entries[0][1] + window_seconds)
                
                return {
                    "allowed": False,
                    "current_count": current_count,
                    "limit": limit,
                    "reset_time": reset_time,
                    "retry_after": window_seconds
                }
            
            # Add current request
            self.client.zadd(redis_key, {str(current_time): current_time})
            
            # Set expiry for cleanup
            self.client.expire(redis_key, window_seconds + 1)
            
            return {
                "allowed": True,
                "current_count": current_count + 1,
                "limit": limit,
                "remaining": limit - current_count - 1
            }
            
        except Exception as e:
            logger.error("Rate limit check failed", identifier=identifier, error=str(e))
            # Allow request on error
            return {"allowed": True, "error": str(e)}
    
    def reset_rate_limit(self, identifier: str) -> bool:
        """Reset rate limit for identifier"""
        try:
            redis_key = self._generate_key("rate_limit", identifier)
            result = self.client.delete(redis_key)
            logger.info("Rate limit reset", identifier=identifier)
            return bool(result)
        except Exception as e:
            logger.error("Rate limit reset failed", identifier=identifier, error=str(e))
            return False
    
    # List Operations
    def list_push(self, list_key: str, *values) -> int:
        """Push values to Redis list"""
        try:
            redis_key = self._generate_key("list", list_key)
            serialized_values = [self._serialize_value(v) for v in values]
            result = self.client.lpush(redis_key, *serialized_values)
            logger.debug("Redis list push", list_key=list_key, count=len(values))
            return result
        except Exception as e:
            logger.error("Redis list push failed", list_key=list_key, error=str(e))
            return 0
    
    def list_pop(self, list_key: str, count: int = 1) -> List[Any]:
        """Pop values from Redis list"""
        try:
            redis_key = self._generate_key("list", list_key)
            values = []
            
            for _ in range(count):
                value = self.client.rpop(redis_key)
                if value is None:
                    break
                values.append(self._deserialize_value(value))
            
            logger.debug("Redis list pop", list_key=list_key, count=len(values))
            return values
            
        except Exception as e:
            logger.error("Redis list pop failed", list_key=list_key, error=str(e))
            return []
    
    def list_length(self, list_key: str) -> int:
        """Get Redis list length"""
        try:
            redis_key = self._generate_key("list", list_key)
            return self.client.llen(redis_key)
        except Exception as e:
            logger.error("Redis list length failed", list_key=list_key, error=str(e))
            return 0
    
    # Set Operations
    def set_add(self, set_key: str, *values) -> int:
        """Add values to Redis set"""
        try:
            redis_key = self._generate_key("set", set_key)
            serialized_values = [self._serialize_value(v) for v in values]
            result = self.client.sadd(redis_key, *serialized_values)
            logger.debug("Redis set add", set_key=set_key, count=len(values))
            return result
        except Exception as e:
            logger.error("Redis set add failed", set_key=set_key, error=str(e))
            return 0
    
    def set_members(self, set_key: str) -> List[Any]:
        """Get all members of Redis set"""
        try:
            redis_key = self._generate_key("set", set_key)
            members = self.client.smembers(redis_key)
            return [self._deserialize_value(m) for m in members]
        except Exception as e:
            logger.error("Redis set members failed", set_key=set_key, error=str(e))
            return []
    
    def set_is_member(self, set_key: str, value: Any) -> bool:
        """Check if value is member of Redis set"""
        try:
            redis_key = self._generate_key("set", set_key)
            serialized_value = self._serialize_value(value)
            return bool(self.client.sismember(redis_key, serialized_value))
        except Exception as e:
            logger.error("Redis set is member failed", set_key=set_key, error=str(e))
            return False
    
    # Utility Functions
    def flush_cache(self, pattern: Optional[str] = None) -> int:
        """Flush cache entries matching pattern"""
        try:
            if pattern:
                redis_pattern = self._generate_key("cache", pattern)
                keys = self.client.keys(redis_pattern)
            else:
                keys = self.client.keys(self._generate_key("cache", "*"))
            
            if keys:
                deleted = self.client.delete(*keys)
                logger.info("Cache flushed", pattern=pattern, deleted_count=deleted)
                return deleted
            return 0
            
        except Exception as e:
            logger.error("Cache flush failed", pattern=pattern, error=str(e))
            return 0
    
    def get_stats(self) -> Dict:
        """Get Redis statistics"""
        try:
            info = self.client.info()
            
            stats = {
                "connected_clients": info.get("connected_clients", 0),
                "used_memory_human": info.get("used_memory_human", "0B"),
                "used_memory": info.get("used_memory", 0),
                "keyspace_hits": info.get("keyspace_hits", 0),
                "keyspace_misses": info.get("keyspace_misses", 0),
                "total_commands_processed": info.get("total_commands_processed", 0),
                "uptime_in_seconds": info.get("uptime_in_seconds", 0)
            }
            
            # Calculate hit rate
            hits = stats["keyspace_hits"]
            misses = stats["keyspace_misses"]
            total_requests = hits + misses
            
            if total_requests > 0:
                stats["hit_rate"] = round((hits / total_requests) * 100, 2)
            else:
                stats["hit_rate"] = 0.0
            
            # Count delPHI keys
            delPHI_keys = self.client.keys("delPHI:*")
            stats["delPHI_keys_count"] = len(delPHI_keys)
            
            return stats
            
        except Exception as e:
            logger.error("Redis stats failed", error=str(e))
            return {}
    
    def close(self):
        """Close Redis connection"""
        if self._client:
            self._client.close()
            logger.info("Redis connection closed")

# Decorator for automatic caching
def redis_cache(key_prefix: str, ttl: Optional[int] = None):
    """Decorator for automatic function result caching"""
    def decorator(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            # Generate cache key from function name and arguments
            key_parts = [key_prefix, func.__name__]
            key_parts.extend(str(arg) for arg in args)
            key_parts.extend(f"{k}={v}" for k, v in sorted(kwargs.items()))
            
            cache_key = hashlib.md5(":".join(key_parts).encode()).hexdigest()
            
            # Try to get from cache
            cached_result = redis_manager.get(cache_key)
            if cached_result is not None:
                logger.debug("Cache hit for function", function=func.__name__, cache_key=cache_key)
                return cached_result
            
            # Execute function and cache result
            result = await func(*args, **kwargs)
            redis_manager.set(cache_key, result, ttl)
            
            logger.debug("Function result cached", function=func.__name__, cache_key=cache_key)
            return result
        
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            # Generate cache key from function name and arguments
            key_parts = [key_prefix, func.__name__]
            key_parts.extend(str(arg) for arg in args)
            key_parts.extend(f"{k}={v}" for k, v in sorted(kwargs.items()))
            
            cache_key = hashlib.md5(":".join(key_parts).encode()).hexdigest()
            
            # Try to get from cache
            cached_result = redis_manager.get(cache_key)
            if cached_result is not None:
                logger.debug("Cache hit for function", function=func.__name__, cache_key=cache_key)
                return cached_result
            
            # Execute function and cache result
            result = func(*args, **kwargs)
            redis_manager.set(cache_key, result, ttl)
            
            logger.debug("Function result cached", function=func.__name__, cache_key=cache_key)
            return result
        
        return async_wrapper if asyncio.iscoroutinefunction(func) else sync_wrapper
    return decorator

# Global Redis manager instance
redis_manager = RedisManager()
