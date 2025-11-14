"""
delPHI Oracle - Playwright Crawler
Headless browser fallback for when Nitter API fails
"""

import asyncio
from typing import List, Dict, Optional, Any
from datetime import datetime
from dataclasses import dataclass

try:
    from playwright.async_api import async_playwright, Browser, Page
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError


@dataclass
class CrawledProfile:
    """Profile data from crawler"""
    username: str
    display_name: str
    bio: str
    followers_count: int
    following_count: int
    posts_count: int
    verified: bool
    location: Optional[str]
    website: Optional[str]
    avatar_url: Optional[str]


@dataclass
class CrawledPost:
    """Post data from crawler"""
    id: str
    text: str
    author: str
    created_at: str
    likes: int
    retweets: int
    replies: int
    media_urls: List[str]


class PlaywrightCrawler:
    """Headless browser crawler for Nitter fallback"""
    
    def __init__(self, nitter_instance: str = "nitter.net"):
        if not PLAYWRIGHT_AVAILABLE:
            raise ProcessingError("Playwright not installed")
        
        self.nitter_instance = nitter_instance
        self.browser: Optional[Browser] = None
    
    async def __aenter__(self):
        await self.start()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
    
    async def start(self):
        """Start browser"""
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(headless=True)
        logger.info("Playwright browser started")
    
    async def close(self):
        """Close browser"""
        if self.browser:
            await self.browser.close()
        if hasattr(self, 'playwright'):
            await self.playwright.stop()
        logger.info("Playwright browser closed")
    
    @monitor_performance("crawl_profile")
    async def crawl_profile(self, username: str) -> Optional[CrawledProfile]:
        """Crawl user profile"""
        if not self.browser:
            await self.start()
        
        page = await self.browser.new_page()
        
        try:
            url = f"https://{self.nitter_instance}/{username}"
            await page.goto(url, wait_until="networkidle", timeout=15000)
            await page.wait_for_timeout(2000)
            
            # Extract profile data
            display_name = await page.locator(".profile-card-fullname").inner_text() if await page.locator(".profile-card-fullname").count() > 0 else username
            bio = await page.locator(".profile-bio").inner_text() if await page.locator(".profile-bio").count() > 0 else ""
            
            # Extract stats
            stats_text = await page.locator(".profile-statlist").inner_text() if await page.locator(".profile-statlist").count() > 0 else ""
            
            followers = 0
            following = 0
            posts = 0
            
            if stats_text:
                import re
                followers_match = re.search(r'(\d+(?:,\d+)*)\s*Followers', stats_text)
                following_match = re.search(r'(\d+(?:,\d+)*)\s*Following', stats_text)
                posts_match = re.search(r'(\d+(?:,\d+)*)\s*Posts', stats_text)
                
                if followers_match:
                    followers = int(followers_match.group(1).replace(',', ''))
                if following_match:
                    following = int(following_match.group(1).replace(',', ''))
                if posts_match:
                    posts = int(posts_match.group(1).replace(',', ''))
            
            verified = await page.locator(".verified-icon").count() > 0
            
            location = await page.locator(".profile-location").inner_text() if await page.locator(".profile-location").count() > 0 else None
            website = await page.locator(".profile-website a").get_attribute("href") if await page.locator(".profile-website a").count() > 0 else None
            avatar_url = await page.locator(".profile-card-avatar").get_attribute("src") if await page.locator(".profile-card-avatar").count() > 0 else None
            
            profile = CrawledProfile(
                username=username,
                display_name=display_name,
                bio=bio,
                followers_count=followers,
                following_count=following,
                posts_count=posts,
                verified=verified,
                location=location,
                website=website,
                avatar_url=avatar_url
            )
            
            logger.info("Profile crawled", username=username)
            return profile
            
        except Exception as e:
            logger.error("Profile crawl failed", username=username, error=str(e))
            return None
        finally:
            await page.close()
    
    @monitor_performance("crawl_posts")
    async def crawl_posts(self, username: str, max_posts: int = 20) -> List[CrawledPost]:
        """Crawl user posts"""
        if not self.browser:
            await self.start()
        
        page = await self.browser.new_page()
        posts = []
        
        try:
            url = f"https://{self.nitter_instance}/{username}"
            await page.goto(url, wait_until="networkidle", timeout=15000)
            await page.wait_for_timeout(2000)
            
            # Get post elements
            post_elements = await page.locator(".timeline-item").all()
            
            for i, post_elem in enumerate(post_elements[:max_posts]):
                try:
                    # Extract post data
                    text_elem = post_elem.locator(".tweet-content")
                    text = await text_elem.inner_text() if await text_elem.count() > 0 else ""
                    
                    # Get post link for ID
                    link_elem = post_elem.locator(".tweet-link")
                    link = await link_elem.get_attribute("href") if await link_elem.count() > 0 else ""
                    post_id = link.split("/")[-1].replace("#m", "") if link else f"crawled_{i}"
                    
                    # Get timestamp
                    time_elem = post_elem.locator(".tweet-date a")
                    created_at = await time_elem.get_attribute("title") if await time_elem.count() > 0 else ""
                    
                    # Get stats
                    stats_text = await post_elem.locator(".tweet-stats").inner_text() if await post_elem.locator(".tweet-stats").count() > 0 else ""
                    
                    likes = 0
                    retweets = 0
                    replies = 0
                    
                    if stats_text:
                        import re
                        likes_match = re.search(r'(\d+)\s*Likes', stats_text)
                        retweets_match = re.search(r'(\d+)\s*Retweets', stats_text)
                        replies_match = re.search(r'(\d+)\s*Replies', stats_text)
                        
                        if likes_match:
                            likes = int(likes_match.group(1))
                        if retweets_match:
                            retweets = int(retweets_match.group(1))
                        if replies_match:
                            replies = int(replies_match.group(1))
                    
                    # Get media URLs
                    media_urls = []
                    media_elems = await post_elem.locator(".attachment img").all()
                    for media_elem in media_elems:
                        src = await media_elem.get_attribute("src")
                        if src:
                            media_urls.append(src)
                    
                    post = CrawledPost(
                        id=post_id,
                        text=text,
                        author=username,
                        created_at=created_at,
                        likes=likes,
                        retweets=retweets,
                        replies=replies,
                        media_urls=media_urls
                    )
                    
                    posts.append(post)
                    
                except Exception as e:
                    logger.warning("Failed to parse post", index=i, error=str(e))
            
            logger.info("Posts crawled", username=username, count=len(posts))
            return posts
            
        except Exception as e:
            logger.error("Posts crawl failed", username=username, error=str(e))
            return []
        finally:
            await page.close()


# Utility functions
async def crawl_profile_fallback(username: str, nitter_instance: str = "nitter.net") -> Optional[Dict[str, Any]]:
    """Quick function to crawl profile as fallback"""
    if not PLAYWRIGHT_AVAILABLE:
        logger.error("Playwright not available")
        return None
    
    async with PlaywrightCrawler(nitter_instance) as crawler:
        profile = await crawler.crawl_profile(username)
        if profile:
            return {
                'username': profile.username,
                'display_name': profile.display_name,
                'bio': profile.bio,
                'followers_count': profile.followers_count,
                'following_count': profile.following_count,
                'posts_count': profile.posts_count,
                'verified': profile.verified,
                'location': profile.location,
                'website': profile.website
            }
    return None


async def crawl_posts_fallback(username: str, max_posts: int = 20) -> List[Dict[str, Any]]:
    """Quick function to crawl posts as fallback"""
    if not PLAYWRIGHT_AVAILABLE:
        logger.error("Playwright not available")
        return []
    
    async with PlaywrightCrawler() as crawler:
        posts = await crawler.crawl_posts(username, max_posts)
        return [
            {
                'id': post.id,
                'text': post.text,
                'author': {'username': post.author},
                'created_at': post.created_at,
                'likes': post.likes,
                'retweets': post.retweets,
                'replies': post.replies,
                'media': [{'url': url} for url in post.media_urls]
            }
            for post in posts
        ]
