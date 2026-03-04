"""
delPHI Oracle - Advanced Content Rewording and Thread Generation
Provides intelligent content transformation, thread splitting, and multi-platform adaptation
Now with multi-provider LLM support (OpenAI, Ollama, Anthropic, Gemini)
"""

import asyncio
from typing import List, Dict, Optional, Tuple, Any
from datetime import datetime
import re
import json
from dataclasses import dataclass
from enum import Enum

from ..core.config import config, get_api_key
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.redis_manager import redis_manager, redis_cache
from ..processing.text_processor import text_processor
from ..core.llm_provider import llm_router, LLMProvider, LLMRequest, generate_text

class ContentStyle(Enum):
    """Content style options for rewording"""
    EXPLANATORY = "explanatory and educational"
    CONCISE = "concise and direct"
    ENGAGING = "engaging and conversational"
    PROFESSIONAL = "professional and formal"
    CASUAL = "casual and friendly"
    TECHNICAL = "technical and detailed"
    NARRATIVE = "narrative and storytelling"

class Platform(Enum):
    """Target platforms for content adaptation"""
    TWITTER = "twitter"
    MASTODON = "mastodon"
    LINKEDIN = "linkedin"
    REDDIT = "reddit"
    BLOG = "blog"

@dataclass
class RewordingRequest:
    """Request for content rewording"""
    original_content: str
    target_style: ContentStyle
    target_platform: Platform
    max_length: Optional[int] = None
    preserve_mentions: bool = True
    preserve_hashtags: bool = True
    add_context: bool = False
    split_into_thread: bool = False
    llm_provider: Optional[LLMProvider] = None  # New: allow provider selection

@dataclass
class RewordedContent:
    """Result of content rewording"""
    original_text: str
    reworded_text: str
    style_used: ContentStyle
    platform: Platform
    thread_parts: List[str]
    word_count: int
    character_count: int
    estimated_reading_time: float
    sentiment_change: Dict[str, float]
    key_topics_preserved: List[str]
    processing_time: float
    llm_provider: Optional[LLMProvider] = None  # New: track which provider was used
    cost_usd: float = 0.0  # New: track cost

class AdvancedReworder:
    """
    Advanced content rewording with multi-provider LLM support and rule-based approaches.
    
    Supports:
    - OpenAI (GPT-4o, GPT-4o-mini, GPT-3.5)
    - Ollama (local LLMs: llama3.1, mistral, mixtral, etc.)
    - Anthropic (Claude 3)
    - Google (Gemini)
    - Automatic fallback on provider failure
    - Rule-based fallback when no LLM available
    """

    def __init__(self, preferred_provider: Optional[LLMProvider] = None):
        self.preferred_provider = preferred_provider
        self.platform_limits = {
            Platform.TWITTER: 280,
            Platform.MASTODON: 500,
            Platform.LINKEDIN: 3000,
            Platform.REDDIT: 10000,
            Platform.BLOG: None
        }
        self._check_llm_availability()

    def _check_llm_availability(self):
        """Check which LLM providers are available"""
        available_providers = list(llm_router.providers.keys())
        
        if not available_providers:
            logger.warning("No LLM providers available - will use rule-based rewording only")
        else:
            logger.info("LLM providers available", 
                       providers=[p.value for p in available_providers],
                       preferred=self.preferred_provider.value if self.preferred_provider else "auto")
    
    @monitor_performance("content_reword")
    async def reword_content(self, request: RewordingRequest) -> RewordedContent:
        """Reword content according to specifications"""
        start_time = datetime.utcnow()

        try:
            # Analyze original content
            original_analysis = text_processor.process_text(request.original_content, include_embedding=False)

            # Determine target length
            max_length = request.max_length
            if max_length is None and request.target_platform in self.platform_limits:
                max_length = self.platform_limits[request.target_platform]

            # Perform rewording
            # Use AI if content is long enough and LLM is available
            if len(request.original_content) > 50:
                reworded_text, llm_info = await self._reword_with_ai(request, max_length)
            else:
                reworded_text = self._reword_with_rules(request, max_length)
                llm_info = {"provider": None, "cost": 0.0}

            # Split into thread if requested
            thread_parts = []
            if request.split_into_thread:
                thread_parts = self._split_into_thread(reworded_text, request.target_platform)
            else:
                thread_parts = [reworded_text]

            # Analyze reworded content
            reworded_analysis = text_processor.process_text(reworded_text, include_embedding=False)

            # Calculate sentiment change
            sentiment_change = {
                'original_compound': original_analysis.sentiment['compound'],
                'reworded_compound': reworded_analysis.sentiment['compound'],
                'change': reworded_analysis.sentiment['compound'] - original_analysis.sentiment['compound']
            }

            # Find preserved topics
            original_keywords = set(original_analysis.keywords)
            reworded_keywords = set(reworded_analysis.keywords)
            preserved_topics = list(original_keywords.intersection(reworded_keywords))

            processing_time = (datetime.utcnow() - start_time).total_seconds()

            result = RewordedContent(
                original_text=request.original_content,
                reworded_text=reworded_text,
                style_used=request.target_style,
                platform=request.target_platform,
                thread_parts=thread_parts,
                word_count=len(reworded_text.split()),
                character_count=len(reworded_text),
                estimated_reading_time=len(reworded_text.split()) / 200.0,  # 200 WPM average
                sentiment_change=sentiment_change,
                key_topics_preserved=preserved_topics,
                processing_time=processing_time,
                llm_provider=llm_info.get("provider"),
                cost_usd=llm_info.get("cost", 0.0)
            )

            logger.info("Content rewording completed",
                       original_length=len(request.original_content),
                       reworded_length=len(reworded_text),
                       style=request.target_style.value,
                       platform=request.target_platform.value,
                       thread_parts=len(thread_parts),
                       llm_provider=llm_info.get("provider", "rule-based"))

            return result

        except Exception as e:
            logger.error("Content rewording failed", error=str(e))
            raise ProcessingError(f"Content rewording failed: {str(e)}")

    @redis_cache("ai_reword", ttl=1800)  # Cache for 30 minutes
    async def _reword_with_ai(self, request: RewordingRequest, max_length: Optional[int]) -> tuple:
        """
        Reword content using multi-provider LLM support.
        Returns tuple: (reworded_text, {"provider": LLMProvider, "cost": float})
        """
        try:
            # Build prompt based on request
            prompt = self._build_ai_prompt(request, max_length)
            
            # Create LLM request
            llm_request = LLMRequest(
                prompt=prompt,
                system_prompt="You are an expert content writer and social media specialist. " +
                             "You excel at adapting content for different platforms and styles while preserving the core message.",
                max_tokens=min(1000, max_length * 2 if max_length else 1000),
                temperature=0.7,
                top_p=1.0
            )
            
            # Generate using LLM router with automatic fallback
            response = await llm_router.generate(
                llm_request,
                provider=request.llm_provider or self.preferred_provider,
                fallback=True
            )
            
            reworded_text = response.content.strip()

            # Post-process to ensure requirements are met
            reworded_text = self._post_process_ai_output(reworded_text, request, max_length)

            logger.debug("AI rewording completed",
                        original_length=len(request.original_content),
                        reworded_length=len(reworded_text),
                        provider=response.provider.value,
                        tokens_used=response.tokens_used,
                        cost_usd=response.cost_usd)

            return reworded_text, {
                "provider": response.provider,
                "model": response.model,
                "cost": response.cost_usd,
                "tokens": response.tokens_used
            }

        except Exception as e:
            logger.warning("AI rewording failed, falling back to rules", error=str(e))
            return self._reword_with_rules(request, max_length), {"provider": None, "cost": 0.0}
    
    def _build_ai_prompt(self, request: RewordingRequest, max_length: Optional[int]) -> str:
        """Build AI prompt for rewording"""
        prompt_parts = [
            f"Rewrite the following content in a {request.target_style.value} style",
            f"for {request.target_platform.value}."
        ]
        
        if max_length:
            prompt_parts.append(f"Keep it under {max_length} characters.")
        
        if request.preserve_mentions:
            prompt_parts.append("Preserve any @mentions exactly as they are.")
        
        if request.preserve_hashtags:
            prompt_parts.append("Preserve any #hashtags exactly as they are.")
        
        if request.add_context:
            prompt_parts.append("Add helpful context and explanations where appropriate.")
        
        prompt_parts.extend([
            "Maintain the core message and key information.",
            "Make it engaging and appropriate for the target audience.",
            "",
            f"Original content: {request.original_content}",
            "",
            "Rewritten content:"
        ])
        
        return " ".join(prompt_parts)
    
    def _post_process_ai_output(self, text: str, request: RewordingRequest, max_length: Optional[int]) -> str:
        """Post-process AI output to ensure requirements"""
        # Remove any quotes that AI might have added
        text = text.strip('"\'')
        
        # Ensure length limit
        if max_length and len(text) > max_length:
            # Try to truncate at sentence boundary
            sentences = text.split('. ')
            truncated = ""
            for sentence in sentences:
                if len(truncated + sentence + '. ') <= max_length:
                    truncated += sentence + '. '
                else:
                    break
            text = truncated.rstrip('. ') + '.'
            
            # If still too long, hard truncate
            if len(text) > max_length:
                text = text[:max_length-3] + "..."
        
        return text
    
    def _reword_with_rules(self, request: RewordingRequest, max_length: Optional[int]) -> str:
        """Reword content using rule-based approach"""
        text = request.original_content
        
        # Apply style-specific transformations
        if request.target_style == ContentStyle.CONCISE:
            text = self._make_concise(text)
        elif request.target_style == ContentStyle.EXPLANATORY:
            text = self._make_explanatory(text)
        elif request.target_style == ContentStyle.ENGAGING:
            text = self._make_engaging(text)
        elif request.target_style == ContentStyle.PROFESSIONAL:
            text = self._make_professional(text)
        elif request.target_style == ContentStyle.CASUAL:
            text = self._make_casual(text)
        
        # Apply platform-specific adaptations
        text = self._adapt_for_platform(text, request.target_platform)
        
        # Ensure length limit
        if max_length and len(text) > max_length:
            text = self._truncate_intelligently(text, max_length)
        
        return text
    
    def _make_concise(self, text: str) -> str:
        """Make text more concise"""
        # Remove filler words
        filler_words = ['really', 'very', 'quite', 'rather', 'somewhat', 'actually', 'basically', 'literally']
        for word in filler_words:
            text = re.sub(rf'\b{word}\b', '', text, flags=re.IGNORECASE)
        
        # Simplify phrases
        replacements = {
            r'in order to': 'to',
            r'due to the fact that': 'because',
            r'at this point in time': 'now',
            r'for the purpose of': 'to',
            r'in the event that': 'if'
        }
        
        for pattern, replacement in replacements.items():
            text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
        
        # Clean up extra spaces
        text = re.sub(r'\s+', ' ', text).strip()
        
        return text
    
    def _make_explanatory(self, text: str) -> str:
        """Make text more explanatory"""
        # Add context for technical terms (simple approach)
        # This would be enhanced with a knowledge base in production
        
        # Add transition words
        if not text.startswith(('Here', 'This', 'Let me', 'To understand')):
            text = "Here's what this means: " + text
        
        return text
    
    def _make_engaging(self, text: str) -> str:
        """Make text more engaging"""
        # Add engaging starters
        engaging_starters = [
            "🧵 Thread: ",
            "💡 Insight: ",
            "🔥 Hot take: ",
            "📈 Trend alert: ",
            "🚀 Breaking: "
        ]
        
        # Simple engagement enhancement
        if not any(text.startswith(starter) for starter in engaging_starters):
            text = "💡 " + text
        
        return text
    
    def _make_professional(self, text: str) -> str:
        """Make text more professional"""
        # Replace casual language
        replacements = {
            r'\bawesome\b': 'excellent',
            r'\bgreat\b': 'significant',
            r'\bcool\b': 'interesting',
            r'\bstuff\b': 'content',
            r'\bguys\b': 'everyone'
        }
        
        for pattern, replacement in replacements.items():
            text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
        
        return text
    
    def _make_casual(self, text: str) -> str:
        """Make text more casual"""
        # Add casual elements
        if not re.search(r'[!?]', text):
            text = text.rstrip('.') + '!'
        
        return text
    
    def _adapt_for_platform(self, text: str, platform: Platform) -> str:
        """Adapt text for specific platform"""
        if platform == Platform.TWITTER:
            # Add Twitter-specific elements
            if not re.search(r'#\w+', text):
                # Could add relevant hashtags based on content analysis
                pass
        
        elif platform == Platform.LINKEDIN:
            # Make more professional and add call-to-action
            if not text.endswith(('?', '!')):
                text += "\n\nWhat are your thoughts on this?"
        
        elif platform == Platform.REDDIT:
            # Add Reddit-style formatting
            text = text.replace('\n', '\n\n')  # Reddit likes double line breaks
        
        return text
    
    def _truncate_intelligently(self, text: str, max_length: int) -> str:
        """Truncate text while preserving meaning"""
        if len(text) <= max_length:
            return text
        
        # Try to truncate at sentence boundary
        sentences = text.split('. ')
        truncated = ""
        
        for sentence in sentences:
            if len(truncated + sentence + '. ') <= max_length - 3:  # Leave room for "..."
                truncated += sentence + '. '
            else:
                break
        
        if truncated:
            return truncated.rstrip('. ') + '...'
        else:
            # Hard truncate if no sentence boundary works
            return text[:max_length-3] + '...'
    
    def _split_into_thread(self, text: str, platform: Platform) -> List[str]:
        """Split text into thread parts"""
        max_length = self.platform_limits.get(platform, 280)
        
        if max_length is None or len(text) <= max_length:
            return [text]
        
        # Split by sentences first
        sentences = text.split('. ')
        thread_parts = []
        current_part = ""
        part_number = 1
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            
            # Add period back if it's not the last sentence
            if not sentence.endswith(('.', '!', '?')):
                sentence += '.'
            
            # Check if adding this sentence would exceed limit
            thread_indicator = f"{part_number}/🧵 "
            test_part = thread_indicator + current_part + sentence
            
            if len(test_part) <= max_length:
                current_part += sentence + " "
            else:
                # Finalize current part
                if current_part:
                    final_part = f"{part_number}/🧵 " + current_part.strip()
                    thread_parts.append(final_part)
                    part_number += 1
                
                # Start new part
                current_part = sentence + " "
        
        # Add final part
        if current_part:
            final_part = f"{part_number}/🧵 " + current_part.strip()
            thread_parts.append(final_part)
        
        # Update thread indicators with total count
        total_parts = len(thread_parts)
        for i, part in enumerate(thread_parts):
            thread_parts[i] = part.replace("/🧵", f"/{total_parts}")
        
        return thread_parts
    
    async def reword_batch(self, requests: List[RewordingRequest]) -> List[RewordedContent]:
        """Reword multiple pieces of content"""
        tasks = [self.reword_content(request) for request in requests]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        successful_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error("Batch rewording failed for item", 
                           index=i, 
                           error=str(result))
            else:
                successful_results.append(result)
        
        logger.info("Batch rewording completed", 
                   total_requests=len(requests),
                   successful=len(successful_results))
        
        return successful_results

# Utility functions for common rewording tasks
async def reword_for_twitter(content: str, style: ContentStyle = ContentStyle.ENGAGING) -> RewordedContent:
    """Quick function to reword content for Twitter"""
    reworder = AdvancedReworder()
    request = RewordingRequest(
        original_content=content,
        target_style=style,
        target_platform=Platform.TWITTER,
        split_into_thread=True
    )
    return await reworder.reword_content(request)

async def reword_for_mastodon(content: str, style: ContentStyle = ContentStyle.CASUAL) -> RewordedContent:
    """Quick function to reword content for Mastodon"""
    reworder = AdvancedReworder()
    request = RewordingRequest(
        original_content=content,
        target_style=style,
        target_platform=Platform.MASTODON,
        split_into_thread=False
    )
    return await reworder.reword_content(request)

async def create_explanatory_thread(content: str, platform: Platform = Platform.TWITTER) -> List[str]:
    """Create an explanatory thread from content"""
    reworder = AdvancedReworder()
    request = RewordingRequest(
        original_content=content,
        target_style=ContentStyle.EXPLANATORY,
        target_platform=platform,
        split_into_thread=True,
        add_context=True
    )
    result = await reworder.reword_content(request)
    return result.thread_parts

# Global reworder instance
reworder = AdvancedReworder()


class ThreadPoster:
    """Handles posting threads to various platforms"""
    
    def __init__(self):
        self.twitter_client = None
        self.mastodon_client = None
        self._initialize_clients()
    
    def _initialize_clients(self):
        """Initialize social media clients"""
        # Twitter/X client
        try:
            import tweepy
            bearer_token = get_api_key("twitter_bearer")
            consumer_key = get_api_key("twitter_consumer_key")
            consumer_secret = get_api_key("twitter_consumer_secret")
            access_token = get_api_key("twitter_access_token")
            access_secret = get_api_key("twitter_access_secret")
            
            if all([bearer_token, consumer_key, consumer_secret, access_token, access_secret]):
                self.twitter_client = tweepy.Client(
                    bearer_token=bearer_token,
                    consumer_key=consumer_key,
                    consumer_secret=consumer_secret,
                    access_token=access_token,
                    access_token_secret=access_secret
                )
                logger.info("Twitter client initialized")
        except Exception as e:
            logger.warning("Twitter client initialization failed", error=str(e))
        
        # Mastodon client
        try:
            from mastodon import Mastodon
            access_token = get_api_key("mastodon_access_token")
            api_base = config.get("mastodon", {}).get("api_base_url", "https://mastodon.social")
            
            if access_token:
                self.mastodon_client = Mastodon(
                    access_token=access_token,
                    api_base_url=api_base
                )
                logger.info("Mastodon client initialized")
        except Exception as e:
            logger.warning("Mastodon client initialization failed", error=str(e))
    
    @monitor_performance("post_thread")
    async def post_thread(self, thread_parts: List[str], platform: Platform, 
                         delay_between_posts: float = 2.0) -> Dict[str, Any]:
        """Post a thread to specified platform"""
        if platform == Platform.TWITTER:
            return await self._post_twitter_thread(thread_parts, delay_between_posts)
        elif platform == Platform.MASTODON:
            return await self._post_mastodon_thread(thread_parts, delay_between_posts)
        else:
            raise ProcessingError(f"Posting to {platform.value} not yet implemented")
    
    async def _post_twitter_thread(self, thread_parts: List[str], delay: float) -> Dict[str, Any]:
        """Post thread to Twitter"""
        if not self.twitter_client:
            raise ProcessingError("Twitter client not initialized")
        
        posted_ids = []
        previous_id = None
        
        try:
            for i, part in enumerate(thread_parts):
                # Post tweet
                if previous_id:
                    response = await asyncio.to_thread(
                        self.twitter_client.create_tweet,
                        text=part,
                        in_reply_to_tweet_id=previous_id
                    )
                else:
                    response = await asyncio.to_thread(
                        self.twitter_client.create_tweet,
                        text=part
                    )
                
                tweet_id = response.data['id']
                posted_ids.append(tweet_id)
                previous_id = tweet_id
                
                logger.info("Posted tweet", part_number=i+1, tweet_id=tweet_id)
                
                # Delay between posts to avoid rate limits
                if i < len(thread_parts) - 1:
                    await asyncio.sleep(delay)
            
            return {
                'success': True,
                'platform': 'twitter',
                'thread_id': posted_ids[0],
                'tweet_ids': posted_ids,
                'total_parts': len(posted_ids)
            }
            
        except Exception as e:
            logger.error("Twitter thread posting failed", error=str(e), posted_count=len(posted_ids))
            return {
                'success': False,
                'platform': 'twitter',
                'error': str(e),
                'partial_ids': posted_ids
            }
    
    async def _post_mastodon_thread(self, thread_parts: List[str], delay: float) -> Dict[str, Any]:
        """Post thread to Mastodon"""
        if not self.mastodon_client:
            raise ProcessingError("Mastodon client not initialized")
        
        posted_ids = []
        previous_id = None
        
        try:
            for i, part in enumerate(thread_parts):
                # Post toot
                if previous_id:
                    response = await asyncio.to_thread(
                        self.mastodon_client.status_post,
                        status=part,
                        in_reply_to_id=previous_id
                    )
                else:
                    response = await asyncio.to_thread(
                        self.mastodon_client.status_post,
                        status=part
                    )
                
                toot_id = response['id']
                posted_ids.append(toot_id)
                previous_id = toot_id
                
                logger.info("Posted toot", part_number=i+1, toot_id=toot_id)
                
                # Delay between posts
                if i < len(thread_parts) - 1:
                    await asyncio.sleep(delay)
            
            return {
                'success': True,
                'platform': 'mastodon',
                'thread_id': posted_ids[0],
                'toot_ids': posted_ids,
                'total_parts': len(posted_ids)
            }
            
        except Exception as e:
            logger.error("Mastodon thread posting failed", error=str(e), posted_count=len(posted_ids))
            return {
                'success': False,
                'platform': 'mastodon',
                'error': str(e),
                'partial_ids': posted_ids
            }


class ContentFetcher:
    """Fetches content from various sources for rewording"""
    
    def __init__(self):
        self.nitter_client = None
        self.twitter_client = None
    
    async def fetch_tweet_by_id(self, tweet_id: str, use_nitter: bool = True) -> Dict[str, Any]:
        """Fetch a tweet by ID"""
        if use_nitter:
            try:
                from ..ingestion.nitter_client import NitterClient
                from ..ingestion.source_manager import source_manager
                
                client = await source_manager.get_healthy_client()
                tweet = await client.get_tweet(tweet_id)
                
                if tweet:
                    return {
                        'id': tweet_id,
                        'text': tweet.get('text', ''),
                        'author': tweet.get('author', {}).get('username', ''),
                        'created_at': tweet.get('created_at', ''),
                        'metrics': {
                            'likes': tweet.get('likes', 0),
                            'retweets': tweet.get('retweets', 0),
                            'replies': tweet.get('replies', 0)
                        }
                    }
            except Exception as e:
                logger.warning("Nitter fetch failed, trying Twitter API", error=str(e))
        
        # Fallback to Twitter API
        try:
            import tweepy
            bearer_token = get_api_key("twitter_bearer")
            if bearer_token:
                client = tweepy.Client(bearer_token=bearer_token)
                response = await asyncio.to_thread(
                    client.get_tweet,
                    id=int(tweet_id),
                    tweet_fields=['created_at', 'public_metrics', 'author_id']
                )
                
                tweet = response.data
                return {
                    'id': str(tweet.id),
                    'text': tweet.text,
                    'author': str(tweet.author_id),
                    'created_at': str(tweet.created_at),
                    'metrics': tweet.public_metrics
                }
        except Exception as e:
            logger.error("Failed to fetch tweet", tweet_id=tweet_id, error=str(e))
            raise ProcessingError(f"Could not fetch tweet {tweet_id}")
    
    async def fetch_thread(self, tweet_id: str) -> List[Dict[str, Any]]:
        """Fetch an entire thread starting from a tweet"""
        thread = []
        current_id = tweet_id
        
        while current_id:
            try:
                tweet = await self.fetch_tweet_by_id(current_id)
                thread.append(tweet)
                
                # Check if there's a reply (continuation of thread)
                # This is simplified - in production, would need more sophisticated thread detection
                current_id = None  # For now, just fetch single tweet
                
            except Exception as e:
                logger.warning("Thread fetch incomplete", error=str(e))
                break
        
        return thread
    
    async def search_recent_tweets(self, query: str, max_results: int = 10) -> List[Dict[str, Any]]:
        """Search for recent tweets on a topic"""
        try:
            from ..ingestion.source_manager import source_manager
            
            results = await source_manager.search(query, count=max_results)
            
            return [{
                'id': tweet.get('id', ''),
                'text': tweet.get('text', ''),
                'author': tweet.get('author', {}).get('username', ''),
                'created_at': tweet.get('created_at', ''),
                'metrics': {
                    'likes': tweet.get('likes', 0),
                    'retweets': tweet.get('retweets', 0)
                }
            } for tweet in results]
            
        except Exception as e:
            logger.error("Tweet search failed", query=query, error=str(e))
            return []


# High-level workflow functions
async def fetch_reword_and_post(
    tweet_id: Optional[str] = None,
    search_query: Optional[str] = None,
    target_style: ContentStyle = ContentStyle.EXPLANATORY,
    target_platform: Platform = Platform.TWITTER,
    post_immediately: bool = False
) -> Dict[str, Any]:
    """Complete workflow: fetch, reword, and optionally post"""
    
    fetcher = ContentFetcher()
    reworder_instance = AdvancedReworder()
    poster = ThreadPoster()
    
    # Fetch content
    if tweet_id:
        tweet = await fetcher.fetch_tweet_by_id(tweet_id)
        content = tweet['text']
    elif search_query:
        tweets = await fetcher.search_recent_tweets(search_query, max_results=1)
        if not tweets:
            raise ProcessingError(f"No tweets found for query: {search_query}")
        content = tweets[0]['text']
        tweet_id = tweets[0]['id']
    else:
        raise ProcessingError("Must provide either tweet_id or search_query")
    
    # Reword content
    request = RewordingRequest(
        original_content=content,
        target_style=target_style,
        target_platform=target_platform,
        split_into_thread=True,
        add_context=True
    )
    
    reworded = await reworder_instance.reword_content(request)
    
    result = {
        'original_tweet_id': tweet_id,
        'original_content': content,
        'reworded_content': reworded.reworded_text,
        'thread_parts': reworded.thread_parts,
        'style': target_style.value,
        'platform': target_platform.value,
        'posted': False
    }
    
    # Post if requested
    if post_immediately:
        post_result = await poster.post_thread(reworded.thread_parts, target_platform)
        result['posted'] = post_result['success']
        result['post_details'] = post_result
    
    return result


# Scheduled posting function for periodic automation
async def scheduled_topic_post(
    topic: str,
    style: ContentStyle = ContentStyle.EXPLANATORY,
    platform: Platform = Platform.TWITTER
) -> Dict[str, Any]:
    """Fetch latest content on a topic, reword, and post - for scheduled automation"""
    
    logger.info("Starting scheduled topic post", topic=topic, platform=platform.value)
    
    fetcher = ContentFetcher()
    reworder_instance = AdvancedReworder()
    poster = ThreadPoster()
    
    # Search for recent content
    tweets = await fetcher.search_recent_tweets(topic, max_results=5)
    
    if not tweets:
        logger.warning("No tweets found for scheduled post", topic=topic)
        return {'success': False, 'error': 'No content found'}
    
    # Select most engaging tweet (by metrics)
    best_tweet = max(tweets, key=lambda t: t['metrics']['likes'] + t['metrics']['retweets'])
    
    # Reword and post
    request = RewordingRequest(
        original_content=best_tweet['text'],
        target_style=style,
        target_platform=platform,
        split_into_thread=True,
        add_context=True
    )
    
    reworded = await reworder_instance.reword_content(request)
    post_result = await poster.post_thread(reworded.thread_parts, platform)
    
    return {
        'success': post_result['success'],
        'topic': topic,
        'original_tweet_id': best_tweet['id'],
        'thread_parts': len(reworded.thread_parts),
        'post_details': post_result
    }


# Export instances
thread_poster = ThreadPoster()
content_fetcher = ContentFetcher()
