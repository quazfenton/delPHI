"""
delPHI Oracle - Rate Limiting Middleware
FastAPI rate limiting using Redis and sliding window algorithm
"""

import time
from typing import Optional, Dict, List, Callable
from datetime import datetime, timedelta
from functools import wraps
import asyncio

try:
    import redis.asyncio as aioredis
    AIOREDIS_AVAILABLE = True
except ImportError:
    try:
        import aioredis
        AIOREDIS_AVAILABLE = True
    except ImportError:
        AIOREDIS_AVAILABLE = False
        aioredis = None

from fastapi import Request, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer

from ..core.config import config
from ..core.logging import logger


class RateLimiter:
    """
    Rate limiter using Redis with sliding window algorithm.

    Supports:
    - Per-IP rate limiting
    - Per-user rate limiting
    - Per-endpoint rate limiting
    - Tiered rate limits (different limits for different user types)
    """

    def __init__(self, redis_url: Optional[str] = None):
        self.redis_url = redis_url or config.storage.redis.get("url", "redis://localhost:6379/0")
        self.redis = None
        self._connected = False
        
        if not AIOREDIS_AVAILABLE:
            logger.warning("aioredis not available - rate limiting disabled")
    
    async def connect(self):
        """Connect to Redis"""
        if not AIOREDIS_AVAILABLE:
            return
        
        if not self._connected:
            try:
                self.redis = await aioredis.from_url(
                    self.redis_url,
                    encoding="utf-8",
                    decode_responses=True
                )
                self._connected = True
                logger.info("Rate limiter Redis connection established")
            except Exception as e:
                logger.warning("Rate limiter Redis connection failed, rate limiting disabled", error=str(e))
                self._connected = False
    
    async def disconnect(self):
        """Disconnect from Redis"""
        if self.redis:
            await self.redis.close()
            self._connected = False
    
    async def is_rate_limited(
        self,
        identifier: str,
        limit: int = 60,
        window_seconds: int = 60
    ) -> Dict:
        """
        Check if identifier is rate limited using sliding window.
        
        Args:
            identifier: Unique identifier (IP, user ID, API key)
            limit: Maximum requests allowed in window
            window_seconds: Time window in seconds
        
        Returns:
            Dict with rate limit info
        """
        if not self._connected:
            # If Redis not connected, allow request but log warning
            return {"allowed": True, "warning": "Rate limiter not connected"}
        
        try:
            now = time.time()
            window_start = now - window_seconds
            
            key = f"ratelimit:{identifier}"
            
            # Use Redis pipeline for atomic operations
            async with self.redis.pipeline() as pipe:
                # Remove old entries outside window
                await pipe.zremrangebyscore(key, 0, window_start)
                
                # Count current requests in window
                await pipe.zcard(key)
                
                # Execute
                results = await pipe.execute()
                current_count = results[1]
            
            if current_count >= limit:
                # Get oldest entry to calculate reset time
                oldest = await self.redis.zrange(key, 0, 0, withscores=True)
                reset_time = None
                if oldest:
                    reset_time = datetime.fromtimestamp(oldest[0][1] + window_seconds)
                
                return {
                    "allowed": False,
                    "current_count": current_count,
                    "limit": limit,
                    "remaining": 0,
                    "reset_time": reset_time,
                    "retry_after": window_seconds
                }
            
            # Add current request
            async with self.redis.pipeline() as pipe:
                await pipe.zadd(key, {f"{now}": now})
                await pipe.expire(key, window_seconds + 1)
                await pipe.execute()
            
            return {
                "allowed": True,
                "current_count": current_count + 1,
                "limit": limit,
                "remaining": limit - current_count - 1,
                "reset_time": datetime.fromtimestamp(now + window_seconds)
            }
            
        except Exception as e:
            logger.error("Rate limit check failed", identifier=identifier, error=str(e))
            # Allow request on error (fail open)
            return {"allowed": True, "error": str(e)}
    
    def get_rate_limit_headers(self, limit_info: Dict) -> Dict[str, str]:
        """Get rate limit headers for response"""
        headers = {
            "X-RateLimit-Limit": str(limit_info.get("limit", 0)),
            "X-RateLimit-Remaining": str(limit_info.get("remaining", 0)),
        }
        
        if limit_info.get("reset_time"):
            reset_timestamp = int(limit_info["reset_time"].timestamp())
            headers["X-RateLimit-Reset"] = str(reset_timestamp)
        
        if not limit_info.get("allowed") and limit_info.get("retry_after"):
            headers["Retry-After"] = str(limit_info["retry_after"])
        
        return headers


# Global rate limiter instance
rate_limiter = RateLimiter()


# Rate limit tiers
class RateLimitTiers:
    """Predefined rate limit tiers"""
    
    # Anonymous/unauthenticated users
    ANONYMOUS = {"limit": 20, "window": 60}  # 20 requests per minute
    
    # Authenticated users
    AUTHENTICATED = {"limit": 100, "window": 60}  # 100 requests per minute
    
    # Premium users
    PREMIUM = {"limit": 500, "window": 60}  # 500 requests per minute
    
    # API keys (basic)
    API_KEY_BASIC = {"limit": 60, "window": 60}  # 60 requests per minute
    
    # API keys (premium)
    API_KEY_PREMIUM = {"limit": 1000, "window": 60}  # 1000 requests per minute
    
    # Aggressive endpoints (posting, etc.)
    AGGRESSIVE = {"limit": 10, "window": 60}  # 10 requests per minute
    
    # Read-only endpoints
    READ_ONLY = {"limit": 200, "window": 60}  # 200 requests per minute


# Rate limit decorator
def rate_limit(
    limit: int = 60,
    window: int = 60,
    key_func: Optional[Callable] = None,
    skip_if_auth: bool = False
):
    """
    Rate limit decorator for FastAPI routes.
    
    Args:
        limit: Maximum requests allowed
        window: Time window in seconds
        key_func: Function to extract identifier from request
        skip_if_auth: Skip rate limiting for authenticated users
    
    Example:
        @app.get("/api/data")
        @rate_limit(limit=30, window=60)
        async def get_data():
            ...
    """
    def decorator(func):
        @wraps(func)
        async def wrapper(request: Request, *args, **kwargs):
            # Get identifier
            if key_func:
                identifier = key_func(request)
            else:
                # Default: use IP address
                identifier = request.client.host
            
            # Add function name to identifier for per-endpoint limiting
            identifier = f"{func.__name__}:{identifier}"
            
            # Check rate limit
            limit_info = await rate_limiter.is_rate_limited(
                identifier,
                limit=limit,
                window_seconds=window
            )
            
            # Add rate limit headers to response
            request.state.rate_limit_headers = rate_limiter.get_rate_limit_headers(limit_info)
            
            if not limit_info["allowed"]:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded",
                    headers={
                        "Retry-After": str(limit_info.get("retry_after", 60)),
                        **request.state.rate_limit_headers
                    }
                )
            
            return await func(request, *args, **kwargs)
        
        return wrapper
    return decorator


# FastAPI middleware
class RateLimitMiddleware:
    """
    Rate limiting middleware for FastAPI.
    Applies rate limits to all routes by default.
    """
    
    def __init__(self, app):
        self.app = app
        self.whitelist_paths = [
            "/health",
            "/docs",
            "/openapi.json",
            "/redoc"
        ]
    
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        
        request = Request(scope, receive)
        
        # Skip whitelisted paths
        if any(request.url.path.startswith(path) for path in self.whitelist_paths):
            await self.app(scope, receive, send)
            return
        
        # Get client identifier
        client_host = request.client.host
        
        # Check for API key in header
        api_key = request.headers.get("X-API-Key")
        if api_key:
            identifier = f"api_key:{api_key}"
            tier = RateLimitTiers.API_KEY_BASIC
        else:
            # Check for JWT token
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                identifier = f"user:{client_host}"
                tier = RateLimitTiers.AUTHENTICATED
            else:
                identifier = f"ip:{client_host}"
                tier = RateLimitTiers.ANONYMOUS
        
        # Check rate limit
        limit_info = await rate_limiter.is_rate_limited(
            identifier,
            limit=tier["limit"],
            window_seconds=tier["window"]
        )
        
        if not limit_info["allowed"]:
            response = JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": "Rate limit exceeded",
                    "retry_after": limit_info.get("retry_after", 60)
                },
                headers=rate_limiter.get_rate_limit_headers(limit_info)
            )
            await response(scope, receive, send)
            return
        
        # Add rate limit info to request state
        request.state.rate_limit_info = limit_info
        request.state.rate_limit_headers = rate_limiter.get_rate_limit_headers(limit_info)
        
        # Call next middleware or route
        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                
                # Add rate limit headers
                for key, value in request.state.rate_limit_headers.items():
                    headers.append((key.encode(), value.encode()))
                
                message["headers"] = headers
            
            await send(message)
        
        await self.app(scope, receive, send_with_headers)


# Dependency for route-level rate limiting
async def get_rate_limit_info(request: Request) -> Dict:
    """Get current rate limit info"""
    return getattr(request.state, "rate_limit_info", {})


# Initialize rate limiter on startup
async def init_rate_limiter():
    """Initialize rate limiter connection"""
    await rate_limiter.connect()


# Shutdown handler
async def shutdown_rate_limiter():
    """Close rate limiter connection"""
    await rate_limiter.disconnect()
