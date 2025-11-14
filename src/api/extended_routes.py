"""
delPHI Oracle - Extended API Routes
Additional endpoints for alternative platform integrations
"""

from fastapi import APIRouter, HTTPException
from typing import Optional

from ..integrations.extended_platforms import (
    piped, libreddit, teddit, whoogle, searxng, lingva, simplytranslate,
    scribe, wikiless, proxitok, bibliogram, unified_client
)
from ..core.logging import logger


router = APIRouter(prefix="/extended", tags=["extended"])


@router.get("/video/{video_id}")
async def get_video_info(video_id: str):
    """Get video information from Piped"""
    try:
        video = await piped.get_video(video_id)
        if not video:
            raise HTTPException(status_code=404, detail="Video not found")
        return {
            "success": True,
            "video": {
                "id": video.video_id,
                "title": video.title,
                "author": video.author,
                "views": video.views,
                "duration": video.duration
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Video fetch API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/search/videos")
async def search_videos(q: str, limit: int = 10):
    """Search videos on Piped"""
    try:
        results = await piped.search(q, limit)
        return {"success": True, "count": len(results), "results": results}
    except Exception as e:
        logger.error("Video search API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/reddit/{subreddit}")
async def get_subreddit(subreddit: str, sort: str = "hot", limit: int = 25, source: str = "libreddit"):
    """Get posts from subreddit via Libreddit or Teddit"""
    try:
        if source == "teddit":
            posts = await teddit.get_subreddit_posts(subreddit, sort)
        else:
            posts = await libreddit.get_subreddit_posts(subreddit, sort, limit)
        return {"success": True, "subreddit": subreddit, "source": source, "count": len(posts), "posts": posts}
    except Exception as e:
        logger.error("Subreddit fetch API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/search/web")
async def search_web(q: str, engine: str = "whoogle"):
    """Search web using Whoogle or SearXNG"""
    try:
        if engine == "searxng":
            results = await searxng.search(q)
        else:
            results = await whoogle.search(q)
        return {"success": True, "query": q, "engine": engine, "count": len(results), "results": results}
    except Exception as e:
        logger.error("Web search API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/translate")
async def translate_text(text: str, target: str = "en", source: str = "auto", engine: str = "lingva"):
    """Translate text using Lingva or SimplyTranslate"""
    try:
        if engine == "simplytranslate":
            translation = await simplytranslate.translate(text, source, target)
        else:
            translation = await lingva.translate(text, source, target)
        if not translation:
            raise HTTPException(status_code=500, detail="Translation failed")
        return {"success": True, "original": text, "translation": translation, "target": target, "engine": engine}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Translation API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/article/medium")
async def get_medium_article(url: str):
    """Get Medium article via Scribe"""
    try:
        article = await scribe.get_article(url)
        if not article:
            raise HTTPException(status_code=404, detail="Article not found")
        return {"success": True, "article": article}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Article fetch API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/wiki/{title}")
async def get_wiki_article(title: str, lang: str = "en"):
    """Get Wikipedia article via Wikiless"""
    try:
        article = await wikiless.get_article(title, lang)
        if not article:
            raise HTTPException(status_code=404, detail="Article not found")
        return {"success": True, "article": article}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Wiki fetch API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/tiktok/{username}")
async def get_tiktok_videos(username: str, limit: int = 10):
    """Get TikTok user videos via ProxiTok"""
    try:
        videos = await proxitok.get_user_videos(username, limit)
        return {"success": True, "username": username, "count": len(videos), "videos": videos}
    except Exception as e:
        logger.error("TikTok fetch API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/instagram/{username}")
async def get_instagram_posts(username: str, limit: int = 12):
    """Get Instagram posts via Bibliogram"""
    try:
        posts = await bibliogram.get_user_posts(username, limit)
        return {"success": True, "username": username, "count": len(posts), "posts": posts}
    except Exception as e:
        logger.error("Instagram fetch API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/search/all")
async def search_all_platforms(q: str):
    """Search across multiple platforms"""
    try:
        results = await unified_client.search_all(q)
        return {"success": True, "query": q, "results": results}
    except Exception as e:
        logger.error("Multi-platform search API error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))
