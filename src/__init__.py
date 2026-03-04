"""
delPHI Oracle - Main Package Exports
Provides clean imports for all major components
"""

# Core components
from .core.config_enhanced import DelPHIConfig, get_config, load_config
from .core.logging import logger, setup_logging
from .core.security_enhanced import (
    create_access_token,
    verify_token,
    get_password_hash,
    verify_password,
    create_user,
    authenticate_user,
    get_current_user
)
from .core.event_bus import EventBus, Event, EventType, event_bus, on_event, publish_event
from .core.llm_provider import (
    LLMProvider,
    LLMProviderRouter,
    LLMRequest,
    LLMResponse,
    llm_router,
    generate_text
)
from .core.production_utils import ProductionHardening, prod, retry_on_failure, timeout

# Ingestion
from .ingestion.nitter_client_fixed import FixedNitterClient, fixed_nitter_client
from .ingestion.bluesky_client import (
    BlueskyClient,
    bluesky_client,
    get_bluesky_posts,
    get_bluesky_profile,
    search_bluesky,
    post_to_bluesky
)
from .ingestion.rss_watcher import rss_watcher
from .ingestion.source_manager import source_manager

# Storage
from .storage.sqlite_manager import sqlite_manager
from .storage.redis_manager import redis_manager
from .storage.vector_store import (
    ChromaVectorStore,
    SemanticSearchEngine,
    VectorDocument,
    SearchResult,
    get_vector_store,
    index_content,
    semantic_search,
    hybrid_search
)

# Processing
from .processing.text_processor import text_processor, TopicModeler, ContentAnalyzer
from .processing.analytics import (
    AnalyticsEngine,
    EngagementMetrics,
    ContentPrediction,
    TrendDirection,
    analytics_engine,
    get_engagement_metrics,
    predict_performance
)
from .processing.diff_tracker import diff_tracker
from .processing.export_engine import export_engine
from .processing.media_collector import media_collector

# Synthesis
from .synthesis.reworder import (
    AdvancedReworder,
    RewordingRequest,
    RewordedContent,
    ContentStyle,
    Platform,
    reword_for_twitter,
    reword_for_mastodon
)
from .synthesis.aggregator import (
    ContentAggregator,
    AggregationConfig,
    TopicCluster,
    scheduled_aggregation,
    content_aggregator
)

# Agents
from .agents.scheduler import (
    ContentScheduler,
    ScheduledPost,
    PostStatus,
    scheduler,
    schedule_content
)
from .agents.trigger_engine import (
    TriggerEngine,
    TriggerRule,
    TriggerEvent,
    TriggerType,
    ActionType,
    trigger_engine
)

# API
from .api.main_secure import app as secure_api_app
from .api.rate_limiter import rate_limiter, RateLimitTiers, rate_limit

# Search
from .search.query_parser import query_parser

# Integrations
from .integrations.platforms import (
    MastodonIntegration,
    PixelfedIntegration,
    LemmyIntegration,
    InvidiousIntegration,
    MultiPlatformPoster,
    mastodon,
    pixelfed,
    lemmy,
    invidious
)

from .integrations.extended_platforms import (
    PipedIntegration,
    LibredditIntegration,
    WhoogleIntegration,
    LingvaIntegration,
    ScribeIntegration,
    WikilessIntegration,
    ProxiTokIntegration,
    BibliogramIntegration,
    SearXNGIntegration,
    SimplyTranslateIntegration,
    UnifiedFrontendClient,
    piped,
    libreddit,
    teddit,
    whoogle,
    searxng,
    lingva,
    simplytranslate,
    scribe,
    wikiless,
    proxitok,
    bibliogram,
    unified_client
)

# Application
from .app import DelPHIApplication, create_app, get_app

# Version
__version__ = "3.0.0"
__author__ = "delPHI Team"
__all__ = [
    # Core
    'DelPHIConfig',
    'get_config',
    'load_config',
    'logger',
    'setup_logging',
    'create_access_token',
    'verify_token',
    'get_password_hash',
    'verify_password',
    'create_user',
    'authenticate_user',
    'get_current_user',
    'EventBus',
    'Event',
    'EventType',
    'event_bus',
    'on_event',
    'publish_event',
    'LLMProvider',
    'LLMProviderRouter',
    'LLMRequest',
    'LLMResponse',
    'llm_router',
    'generate_text',
    'ProductionHardening',
    'prod',
    'retry_on_failure',
    'timeout',
    
    # Ingestion
    'FixedNitterClient',
    'fixed_nitter_client',
    'BlueskyClient',
    'bluesky_client',
    'get_bluesky_posts',
    'get_bluesky_profile',
    'search_bluesky',
    'post_to_bluesky',
    'rss_watcher',
    'source_manager',
    
    # Storage
    'sqlite_manager',
    'redis_manager',
    'ChromaVectorStore',
    'SemanticSearchEngine',
    'VectorDocument',
    'SearchResult',
    'get_vector_store',
    'index_content',
    'semantic_search',
    'hybrid_search',
    
    # Processing
    'text_processor',
    'TopicModeler',
    'ContentAnalyzer',
    'AnalyticsEngine',
    'EngagementMetrics',
    'ContentPrediction',
    'TrendDirection',
    'analytics_engine',
    'get_engagement_metrics',
    'predict_performance',
    'diff_tracker',
    'export_engine',
    'media_collector',
    
    # Synthesis
    'AdvancedReworder',
    'RewordingRequest',
    'RewordedContent',
    'ContentStyle',
    'Platform',
    'reword_for_twitter',
    'reword_for_mastodon',
    'ContentAggregator',
    'AggregationConfig',
    'TopicCluster',
    'scheduled_aggregation',
    'content_aggregator',
    
    # Agents
    'ContentScheduler',
    'ScheduledPost',
    'PostStatus',
    'scheduler',
    'schedule_content',
    'TriggerEngine',
    'TriggerRule',
    'TriggerEvent',
    'TriggerType',
    'ActionType',
    'trigger_engine',
    
    # API
    'secure_api_app',
    'rate_limiter',
    'RateLimitTiers',
    'rate_limit',
    
    # Search
    'query_parser',
    
    # Integrations
    'MastodonIntegration',
    'PixelfedIntegration',
    'LemmyIntegration',
    'InvidiousIntegration',
    'MultiPlatformPoster',
    'mastodon',
    'pixelfed',
    'lemmy',
    'invidious',
    'PipedIntegration',
    'LibredditIntegration',
    'WhoogleIntegration',
    'LingvaIntegration',
    'ScribeIntegration',
    'WikilessIntegration',
    'ProxiTokIntegration',
    'BibliogramIntegration',
    'SearXNGIntegration',
    'SimplyTranslateIntegration',
    'UnifiedFrontendClient',
    'piped',
    'libreddit',
    'teddit',
    'whoogle',
    'searxng',
    'lingva',
    'simplytranslate',
    'scribe',
    'wikiless',
    'proxitok',
    'bibliogram',
    'unified_client',
    
    # Application
    'DelPHIApplication',
    'create_app',
    'get_app',
    
    # Metadata
    '__version__',
    '__author__'
]
