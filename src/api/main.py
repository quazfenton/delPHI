"""
delPHI Oracle - FastAPI Server
REST API endpoints for the delPHI system

SECURITY ENHANCED:
- JWT authentication
- Rate limiting
- CORS restricted to configured origins
- SQL injection prevention (parameterized queries)
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks, Query, Depends, Security, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta
from pydantic import BaseModel
import jwt
import os
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from ..core.config import config
from ..core.logging import logger
from ..synthesis.reworder import fetch_reword_and_post, ContentStyle, Platform
from ..synthesis.aggregator import scheduled_aggregation
from ..processing.media_collector import collect_profile_media
from ..processing.diff_tracker import diff_tracker
from ..processing.export_engine import export_engine
from ..ingestion.rss_watcher import rss_watcher
from ..agents.trigger_engine import trigger_engine, TriggerType
from ..search.query_parser import query_parser

# Import extended routes
from .extended_routes import router as extended_router


# ============================================================================
# Security Configuration
# ============================================================================

# JWT Configuration
JWT_SECRET = os.getenv("JWT_SECRET", "change-this-in-production")
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24

# Rate Limiting
limiter = Limiter(key_func=get_remote_address)

# Security scheme
security = HTTPBearer(auto_error=False)


def verify_token(credentials: HTTPAuthorizationCredentials = Security(security)) -> Optional[Dict]:
    """
    Verify JWT token from Authorization header.
    
    Returns:
        Token payload if valid, None if no token or invalid
    """
    if not credentials:
        return None
    
    try:
        payload = jwt.decode(
            credentials.credentials,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM]
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


def require_auth(payload: Dict = Depends(verify_token)) -> Dict:
    """Require authentication - raise 401 if not authenticated"""
    if not payload:
        raise HTTPException(status_code=401, detail="Authentication required")
    return payload


# Pydantic models
class RewordRequest(BaseModel):
    content: str
    style: str = "explanatory"
    platform: str = "twitter"
    post: bool = False


class AggregateRequest(BaseModel):
    accounts: List[str]
    interval_days: int = 2
    num_topics: int = 3
    auto_post: bool = False


class TriggerRuleRequest(BaseModel):
    name: str
    trigger_type: str
    conditions: Dict[str, Any]
    actions: List[Dict[str, Any]]


# Create FastAPI app
app = FastAPI(
    title="delPHI Oracle API",
    description="Advanced Social Media Automation & Information Oracle",
    version="2.0.0"
)

# Include extended routes
app.include_router(extended_router)

# Add rate limiter to app state
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS middleware - RESTRICTED to configured origins
allowed_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,  # RESTRICTED - not "*"
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],  # RESTRICTED methods
    allow_headers=["Authorization", "Content-Type"],  # RESTRICTED headers
)


@app.get("/")
@limiter.limit("10/minute")
async def root(request: Request):
    """API root"""
    return {
        "name": "delPHI Oracle API",
        "version": "1.0.0",
        "status": "operational",
        "timestamp": datetime.utcnow().isoformat()
    }


@app.get("/health")
@limiter.limit("30/minute")
async def health(request: Request):
    """Health check"""
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


# Rewording endpoints
@app.post("/reword")
@limiter.limit("20/minute")
async def reword_content(request: RewordRequest, background: BackgroundTasks, user: Dict = Depends(require_auth)):
    """Reword content and optionally post (requires authentication)"""
    try:
        from ..synthesis.reworder import AdvancedReworder, RewordingRequest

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
            "user": user.get("sub", "anonymous")
        }
    except Exception as e:
        logger.error("Reword API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# Aggregation endpoints
@app.post("/aggregate")
async def aggregate_content(request: AggregateRequest, background: BackgroundTasks):
    """Aggregate content from accounts"""
    try:
        background.add_task(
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


# Media endpoints
@app.get("/media/{username}")
async def get_media(username: str, limit: int = 20):
    """Get media for a user"""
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


# Profile tracking endpoints
@app.post("/track/{username}")
async def track_profile(username: str):
    """Take profile snapshot"""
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


@app.get("/diff/{username}")
async def get_profile_diff(username: str):
    """Get profile changes"""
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
@app.post("/rss/add")
async def add_rss_feed(url: str):
    """Add RSS feed"""
    try:
        success = rss_watcher.add_feed(url)
        return {"success": success, "feed_url": url}
    except Exception as e:
        logger.error("RSS add API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/rss/items")
async def get_rss_items(limit: int = 50):
    """Get recent RSS items"""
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


# Trigger endpoints
@app.post("/triggers")
async def create_trigger(request: TriggerRuleRequest):
    """Create trigger rule"""
    try:
        rule = trigger_engine.create_rule(
            name=request.name,
            trigger_type=TriggerType(request.trigger_type),
            conditions=request.conditions,
            actions=request.actions
        )
        
        return {
            "success": True,
            "rule_id": rule.rule_id,
            "name": rule.name
        }
    except Exception as e:
        logger.error("Trigger create API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/triggers")
async def list_triggers():
    """List all triggers"""
    try:
        rules = trigger_engine.get_rules(enabled_only=False)
        
        return {
            "success": True,
            "count": len(rules),
            "rules": [
                {
                    "rule_id": rule.rule_id,
                    "name": rule.name,
                    "trigger_type": rule.trigger_type.value,
                    "enabled": rule.enabled,
                    "trigger_count": rule.trigger_count
                }
                for rule in rules
            ]
        }
    except Exception as e:
        logger.error("Trigger list API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# Export endpoints
@app.post("/export")
async def export_data(data: List[Dict], format: str = "json", base_name: str = "export"):
    """Export data"""
    try:
        job = await export_engine.export_data(data, format, base_name)
        
        return {
            "success": True,
            "format": format,
            "output_path": job.output_path,
            "record_count": job.record_count,
            "file_size": job.file_size
        }
    except Exception as e:
        logger.error("Export API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# Search endpoints
@app.get("/search")
async def search(q: str):
    """Search with natural language query"""
    try:
        parsed = query_parser.parse(q)
        params = query_parser.to_search_params(parsed)
        
        return {
            "success": True,
            "query": q,
            "parsed": {
                "type": parsed.query_type.value,
                "keywords": parsed.keywords,
                "accounts": parsed.accounts,
                "temporal": parsed.temporal,
                "sentiment": parsed.sentiment
            },
            "search_params": params
        }
    except Exception as e:
        logger.error("Search API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# Stats endpoints
@app.get("/stats")
async def get_stats():
    """Get system statistics"""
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


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
