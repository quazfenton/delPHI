"""
delPHI Oracle - Secure FastAPI Server
REST API endpoints with authentication, rate limiting, and security hardening
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks, Query, Depends, status, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.httpsredirect import HTTPSRedirectMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta
from pydantic import BaseModel, EmailStr, Field
import os

from ..core.config import config
from ..core.logging import logger
from ..core.security_enhanced import (
    create_access_token,
    verify_token,
    get_password_hash,
    verify_password,
    create_user,
    authenticate_user,
    get_user_by_email,
    create_api_key,
    get_user_api_keys,
    revoke_api_key,
    get_current_user,
    get_current_active_user,
    api_key_or_jwt_auth,
    init_users_table,
    UserCreate,
    UserLogin
)
from ..api.rate_limiter import (
    rate_limiter,
    init_rate_limiter,
    shutdown_rate_limiter,
    RateLimitMiddleware,
    RateLimitTiers,
    rate_limit
)

# Import existing modules
from ..synthesis.reworder import fetch_reword_and_post, ContentStyle, Platform, AdvancedReworder, RewordingRequest
from ..synthesis.aggregator import scheduled_aggregation
from ..processing.media_collector import collect_profile_media
from ..processing.diff_tracker import diff_tracker
from ..processing.export_engine import export_engine
from ..ingestion.rss_watcher import rss_watcher
from ..agents.trigger_engine import trigger_engine, TriggerType
from ..search.query_parser import query_parser

# Import extended routes
from .extended_routes import router as extended_router


# Pydantic models for API
class RewordRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=10000)
    style: str = Field(default="explanatory", pattern="^(explanatory|concise|engaging|professional|casual|technical|narrative)$")
    platform: str = Field(default="twitter", pattern="^(twitter|mastodon|linkedin|reddit|blog)$")
    post: bool = False


class AggregateRequest(BaseModel):
    accounts: List[str]
    interval_days: int = Field(default=2, ge=1, le=30)
    num_topics: int = Field(default=3, ge=1, le=10)
    auto_post: bool = False


class TriggerRuleRequest(BaseModel):
    name: str
    trigger_type: str
    conditions: Dict[str, Any]
    actions: List[Dict[str, Any]]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 86400  # 24 hours


class UserResponse(BaseModel):
    id: str
    email: str
    name: Optional[str] = None
    role: str = "user"
    is_active: bool = True


class APIKeyResponse(BaseModel):
    key: str
    name: str
    created_at: datetime
    expires_at: Optional[datetime] = None


# Create FastAPI app
app = FastAPI(
    title="delPHI Oracle API",
    description="Advanced Social Media Automation & Information Oracle - Secure Edition",
    version="3.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Include extended routes
app.include_router(extended_router)

# Security middleware
app.add_middleware(HTTPSRedirectMiddleware)  # Force HTTPS in production

# CORS middleware with restricted origins
allowed_origins = os.getenv("DELPHI_ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:8000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "X-API-Key", "Content-Type"],
)

# Rate limiting middleware (added after CORS)
app.add_middleware(RateLimitMiddleware)


# Lifespan events
@app.on_event("startup")
async def startup_event():
    """Initialize on startup"""
    logger.info("delPHI API starting up...")
    init_users_table()
    await init_rate_limiter()
    logger.info("Security modules initialized")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    await shutdown_rate_limiter()
    logger.info("delPHI API shut down")


# Health and status endpoints (no auth required)
@app.get("/")
@rate_limit(limit=30, window=60)
async def root():
    """API root"""
    return {
        "name": "delPHI Oracle API",
        "version": "3.0.0",
        "status": "operational",
        "timestamp": datetime.utcnow().isoformat(),
        "docs": "/docs"
    }


@app.get("/health")
async def health():
    """Health check - no auth required"""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat()
    }


# Authentication endpoints
@app.post("/auth/register", response_model=UserResponse, tags=["Authentication"])
@rate_limit(limit=10, window=60)  # Strict limit for registration
async def register(user_data: UserCreate):
    """Register a new user account"""
    email = user_data.email
    password = user_data.password.get_secret_value()
    name = user_data.name
    
    user = create_user(email=email, password=password, name=name)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    logger.info("New user registered", email=email)
    
    return UserResponse(**user)


@app.post("/auth/login", response_model=TokenResponse, tags=["Authentication"])
@rate_limit(limit=20, window=60)
async def login(credentials: UserLogin):
    """Login and get access token"""
    email = credentials.email
    password = credentials.password.get_secret_value()
    
    user = authenticate_user(email, password)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Create JWT token
    access_token = create_access_token(
        data={"sub": email, "user_id": user["id"], "role": user["role"]},
        expires_delta=timedelta(hours=24)
    )
    
    logger.info("User logged in", email=email)
    
    return TokenResponse(
        access_token=access_token,
        expires_in=86400
    )


@app.get("/auth/me", response_model=UserResponse, tags=["Authentication"])
async def get_current_user_info(current_user: Dict = Depends(get_current_active_user)):
    """Get current user information"""
    return UserResponse(**current_user)


# API Key management
@app.post("/auth/api-keys", response_model=APIKeyResponse, tags=["API Keys"])
async def create_new_api_key(
    name: str,
    expires_in_days: Optional[int] = None,
    current_user: Dict = Depends(get_current_active_user)
):
    """Create a new API key"""
    key = create_api_key(
        user_id=current_user["id"],
        name=name,
        expires_in_days=expires_in_days
    )
    
    return APIKeyResponse(
        key=key,
        name=name,
        created_at=datetime.utcnow(),
        expires_at=datetime.utcnow() + timedelta(days=expires_in_days) if expires_in_days else None
    )


@app.get("/auth/api-keys", tags=["API Keys"])
async def list_api_keys(current_user: Dict = Depends(get_current_active_user)):
    """List all API keys for current user"""
    keys = get_user_api_keys(current_user["id"])
    
    # Don't return full keys, just metadata
    return {
        "keys": [
            {
                "name": k.name,
                "created_at": k.created_at,
                "expires_at": k.expires_at,
                "is_active": k.is_active,
                "last_used": k.last_used,
                "key_prefix": k.key[:20] + "..."
            }
            for k in keys
        ]
    }


@app.delete("/auth/api-keys/{key_prefix}", tags=["API Keys"])
async def delete_api_key(
    key_prefix: str,
    current_user: Dict = Depends(get_current_active_user)
):
    """Revoke an API key"""
    # Find key by prefix
    keys = get_user_api_keys(current_user["id"])
    
    for key in keys:
        if key.key.startswith(key_prefix):
            revoke_api_key(key.key)
            return {"success": True, "message": "API key revoked"}
    
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="API key not found"
    )


# Protected API endpoints with rate limiting
@app.post("/reword", tags=["Content"])
@rate_limit(limit=30, window=60)
async def reword_content(
    request: RewordRequest,
    background_tasks: BackgroundTasks,
    current_user: Dict = Depends(get_current_active_user)
):
    """Reword content (requires authentication)"""
    try:
        reworder = AdvancedReworder()
        reword_req = RewordingRequest(
            original_content=request.content,
            target_style=ContentStyle(request.style),
            target_platform=Platform(request.platform),
            split_into_thread=True
        )

        result = await reworder.reword_content(reword_req)

        return {
            "success": True,
            "reworded_text": result.reworded_text,
            "thread_parts": result.thread_parts,
            "word_count": result.word_count,
            "llm_provider": result.llm_provider.value if result.llm_provider else "rule-based",
            "cost_usd": result.cost_usd
        }
    except Exception as e:
        logger.error("Reword API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/aggregate", tags=["Content"])
@rate_limit(limit=10, window=60)
async def aggregate_content(
    request: AggregateRequest,
    background_tasks: BackgroundTasks,
    current_user: Dict = Depends(get_current_active_user)
):
    """Aggregate content from accounts (requires authentication)"""
    try:
        background_tasks.add_task(
            scheduled_aggregation,
            request.accounts,
            request.interval_days,
            request.num_topics,
            request.auto_post
        )

        return {
            "success": True,
            "message": "Aggregation started",
            "accounts": request.accounts
        }
    except Exception as e:
        logger.error("Aggregate API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# Public endpoints (no auth required, but rate limited)
@app.get("/media/{username}", tags=["Media"])
@rate_limit(limit=60, window=60)
async def get_media(username: str, limit: int = 20):
    """Get media for a user (public, rate limited)"""
    try:
        from ..processing.media_collector import media_collector

        media_items = media_collector.get_media_by_account(username, limit=limit)

        return {
            "success": True,
            "username": username,
            "count": len(media_items),
            "media": [
                {
                    "id": item.id,
                    "url": item.url,
                    "type": item.media_type,
                    "collected_at": item.collected_at.isoformat()
                }
                for item in media_items
            ]
        }
    except Exception as e:
        logger.error("Media API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/track/{username}", tags=["Tracking"])
@rate_limit(limit=20, window=60)
async def track_profile(username: str):
    """Take profile snapshot (public, rate limited)"""
    try:
        snapshot = await diff_tracker.snapshot_profile(username)

        if not snapshot:
            raise HTTPException(status_code=404, detail="Profile not found")

        return {
            "success": True,
            "username": username,
            "snapshot": {
                "followers": snapshot.followers_count,
                "following": snapshot.following_count,
                "posts": snapshot.posts_count,
                "timestamp": snapshot.timestamp.isoformat()
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Track API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/diff/{username}", tags=["Tracking"])
@rate_limit(limit=60, window=60)
async def get_profile_diff(username: str):
    """Get profile changes (public, rate limited)"""
    try:
        diff = diff_tracker.detect_profile_changes(username)

        if not diff:
            return {"success": True, "changes": None, "message": "No changes detected"}

        return {
            "success": True,
            "username": username,
            "changes": diff.changes,
            "change_count": diff.change_count
        }
    except Exception as e:
        logger.error("Diff API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# RSS endpoints
@app.post("/rss/add", tags=["RSS"])
@rate_limit(limit=20, window=60)
async def add_rss_feed(url: str, current_user: Optional[Dict] = Depends(api_key_or_jwt_auth)):
    """Add RSS feed (requires auth)"""
    try:
        success = rss_watcher.add_feed(url)
        return {"success": success, "feed_url": url}
    except Exception as e:
        logger.error("RSS add API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/rss/items", tags=["RSS"])
@rate_limit(limit=60, window=60)
async def get_rss_items(limit: int = 50):
    """Get recent RSS items (public, rate limited)"""
    try:
        items = rss_watcher.get_recent_items(limit=limit)

        return {
            "success": True,
            "count": len(items),
            "items": [
                {
                    "title": item.title,
                    "link": item.link,
                    "published": item.published.isoformat() if item.published else None,
                    "feed_url": item.feed_url
                }
                for item in items
            ]
        }
    except Exception as e:
        logger.error("RSS items API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# Stats endpoint (public)
@app.get("/stats", tags=["System"])
@rate_limit(limit=30, window=60)
async def get_stats():
    """Get system statistics (public, rate limited)"""
    try:
        from ..processing.media_collector import media_collector

        media_stats = media_collector.get_media_stats()
        rss_stats = rss_watcher.get_feed_stats()
        trigger_stats = trigger_engine.get_trigger_stats()

        return {
            "success": True,
            "timestamp": datetime.utcnow().isoformat(),
            "media": media_stats,
            "rss": rss_stats,
            "triggers": trigger_stats
        }
    except Exception as e:
        logger.error("Stats API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# Error handlers
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Handle HTTP exceptions with sanitized error messages"""
    logger.warning("HTTP exception", path=request.url.path, status=exc.status_code)
    
    return {
        "detail": exc.detail,
        "status_code": exc.status_code
    }


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """Handle general exceptions without exposing internals"""
    logger.error("Unhandled exception", path=request.url.path, error=str(exc))
    
    return {
        "detail": "Internal server error",
        "status_code": 500
    }


if __name__ == "__main__":
    import uvicorn
    
    # Check if running in production
    production = os.getenv("DELPHI_PRODUCTION", "false").lower() == "true"
    
    if production:
        logger.info("Running in production mode with HTTPS redirect")
    
    uvicorn.run(app, host="0.0.0.0", port=8000)
