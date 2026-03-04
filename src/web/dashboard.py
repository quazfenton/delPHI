"""
delPHI Oracle - Web Dashboard
FastAPI + HTMX web interface for delPHI
"""

from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBearer
from typing import Optional, Dict, Any
from datetime import datetime, timedelta
import os

from ..core.config import config
from ..core.logging import logger
from ..core.security_enhanced import get_current_active_user
from ..agents.scheduler import scheduler, get_upcoming_posts
from ..processing.analytics import analytics_engine, get_engagement_metrics, predict_performance
from ..storage.vector_store import search_engine, semantic_search
from ..ingestion.rss_watcher import rss_watcher
from ..agents.trigger_engine import trigger_engine

# Create FastAPI app for web dashboard
web_app = FastAPI(title="delPHI Web Dashboard")

# Setup templates and static files
templates_path = os.path.join(os.path.dirname(__file__), "templates")
static_path = os.path.join(os.path.dirname(__file__), "static")

templates = Jinja2Templates(directory=templates_path)
web_app.mount("/static", StaticFiles(directory=static_path), name="static")


# Root dashboard
@web_app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """Main dashboard"""
    try:
        # Get dashboard data
        stats = {
            "scheduler": scheduler.get_stats(),
            "triggers": trigger_engine.get_trigger_stats(),
            "rss": rss_watcher.get_feed_stats()
        }
        
        # Get upcoming posts
        upcoming = get_upcoming_posts(limit=5)
        
        return templates.TemplateResponse("dashboard.html", {
            "request": request,
            "stats": stats,
            "upcoming_posts": upcoming,
            "current_time": datetime.utcnow()
        })
    except Exception as e:
        logger.error("Dashboard error", error=str(e))
        return templates.TemplateResponse("error.html", {
            "request": request,
            "error": str(e)
        })


# Analytics endpoint
@web_app.get("/analytics", response_class=HTMLResponse)
async def analytics_page(request: Request, username: Optional[str] = None, days: int = 30):
    """Analytics page"""
    try:
        dashboard_data = analytics_engine.get_dashboard_data(
            username=username,
            days=days
        )
        
        return templates.TemplateResponse("analytics.html", {
            "request": request,
            "data": dashboard_data,
            "username": username,
            "days": days
        })
    except Exception as e:
        logger.error("Analytics page error", error=str(e))
        return templates.TemplateResponse("error.html", {
            "request": request,
            "error": str(e)
        })


# Scheduler endpoint
@web_app.get("/scheduler", response_class=HTMLResponse)
async def scheduler_page(request: Request):
    """Scheduler/Calendar page"""
    try:
        # Get calendar view for current month
        now = datetime.utcnow()
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if now.month == 12:
            end = now.replace(year=now.year+1, month=1, day=1)
        else:
            end = now.replace(month=now.month+1, day=1)
        
        calendar = scheduler.get_calendar_view(start, end)
        upcoming = get_upcoming_posts(limit=20)
        
        return templates.TemplateResponse("scheduler.html", {
            "request": request,
            "calendar": calendar,
            "upcoming_posts": upcoming,
            "current_month": now.strftime("%B %Y")
        })
    except Exception as e:
        logger.error("Scheduler page error", error=str(e))
        return templates.TemplateResponse("error.html", {
            "request": request,
            "error": str(e)
        })


# Search endpoint
@web_app.get("/search", response_class=HTMLResponse)
async def search_page(request: Request, q: Optional[str] = None):
    """Search page"""
    results = []
    if q:
        results = await semantic_search(q, top_k=20)
    
    return templates.TemplateResponse("search.html", {
        "request": request,
        "query": q or "",
        "results": results,
        "result_count": len(results)
    })


# HTMX endpoints for dynamic content


# Get analytics snippet
@web_app.get("/api/analytics-snippet")
async def analytics_snippet(username: Optional[str] = None):
    """HTMX snippet for analytics"""
    try:
        metrics = get_engagement_metrics(username=username, days=30)
        
        return templates.TemplateResponse("snippets/analytics_card.html", {
            "request": Request,
            "metrics": metrics
        })
    except Exception as e:
        return HTMLResponse(f"<div class='error'>Error: {str(e)}</div>")


# Schedule post form
@web_app.get("/api/schedule-form")
async def schedule_form(request: Request):
    """HTMX form to schedule a post"""
    return templates.TemplateResponse("snippets/schedule_form.html", {
        "request": request
    })


# Schedule post action
@web_app.post("/api/schedule-post")
async def schedule_post_action(
    request: Request,
    content: str,
    platforms: str,
    scheduled_time: str
):
    """HTMX endpoint to schedule a post"""
    try:
        # Parse platforms
        platform_list = [p.strip() for p in platforms.split(",")]
        
        # Parse scheduled time
        schedule_dt = datetime.fromisoformat(scheduled_time)
        
        # Schedule
        post_id = scheduler.schedule_post(
            content=content,
            scheduled_time=schedule_dt,
            platforms=platform_list
        )
        
        # Return success message
        return templates.TemplateResponse("snippets/success_message.html", {
            "request": request,
            "message": f"Post scheduled successfully! ID: {post_id}",
            "hx_swap_oob": "true"
        })
    except Exception as e:
        return HTMLResponse(f"<div class='error'>Error: {str(e)}</div>")


# Get upcoming posts snippet
@web_app.get("/api/upcoming-posts")
async def upcoming_posts_snippet(request: Request, limit: int = 10):
    """HTMX snippet for upcoming posts"""
    try:
        posts = get_upcoming_posts(limit=limit)
        
        return templates.TemplateResponse("snippets/upcoming_posts.html", {
            "request": request,
            "posts": posts
        })
    except Exception as e:
        return HTMLResponse(f"<div class='error'>Error: {str(e)}</div>")


# Predict performance
@web_app.post("/api/predict-performance")
async def predict_performance_endpoint(
    request: Request,
    content: str,
    username: Optional[str] = None
):
    """HTMX endpoint to predict content performance"""
    try:
        prediction = predict_performance(content=content, username=username)
        
        return templates.TemplateResponse("snippets/prediction_result.html", {
            "request": request,
            "prediction": prediction
        })
    except Exception as e:
        return HTMLResponse(f"<div class='error'>Error: {str(e)}</div>")


# Health check
@web_app.get("/health")
async def web_health():
    """Web dashboard health check"""
    return {
        "status": "healthy",
        "dashboard": "operational",
        "timestamp": datetime.utcnow().isoformat()
    }


# Mount to main app
def create_web_app() -> FastAPI:
    """Create and configure web dashboard app"""
    return web_app


# Initialize
logger.info("Web dashboard module loaded")
