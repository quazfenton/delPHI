"""delPHI Integrations Module"""

from .platforms import (
    MastodonIntegration,
    PixelfedIntegration,
    LemmyIntegration,
    InvidiousIntegration,
    MultiPlatformPoster,
    mastodon,
    pixelfed,
    lemmy,
    invidious,
    multi_poster
)

from .extended_platforms import (
    PipedIntegration,
    LibredditIntegration,
    TedditIntegration,
    WhoogleIntegration,
    SearXNGIntegration,
    LingvaIntegration,
    SimplyTranslateIntegration,
    ScribeIntegration,
    WikilessIntegration,
    ProxiTokIntegration,
    BibliogramIntegration,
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

# NEW: Unified Platform Integration (v5.0)
from .unified_platforms import (
    # Platform Types
    PlatformType,
    PostType,
    
    # Data Classes
    PlatformCapabilities,
    PostResult,
    MediaAttachment,
    PostContent,
    
    # Base Class
    PlatformPoster,
    
    # Platform Posters (NEW)
    MastodonPoster,
    BlueskyAdapter,
    ThreadsPoster,
    LinkedInPoster,
    RedditPoster,
    DiscordPoster,
    PixelfedAdapter,
    LemmyAdapter,
    
    # Manager
    UnifiedPlatformManager,
    platform_manager,
    
    # Convenience Functions
    post_to_platform,
    post_to_platforms,
    get_platform_capabilities
)

__all__ = [
    # Original platforms
    'MastodonIntegration',
    'PixelfedIntegration',
    'LemmyIntegration',
    'InvidiousIntegration',
    'MultiPlatformPoster',
    'mastodon',
    'pixelfed',
    'lemmy',
    'invidious',
    'multi_poster',
    
    # Extended platforms
    'PipedIntegration',
    'LibredditIntegration',
    'TedditIntegration',
    'WhoogleIntegration',
    'SearXNGIntegration',
    'LingvaIntegration',
    'SimplyTranslateIntegration',
    'ScribeIntegration',
    'WikilessIntegration',
    'ProxiTokIntegration',
    'BibliogramIntegration',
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
    
    # NEW: Unified Platform Integration (v5.0)
    # Types
    'PlatformType',
    'PostType',
    
    # Data Classes
    'PlatformCapabilities',
    'PostResult',
    'MediaAttachment',
    'PostContent',
    
    # Base Class
    'PlatformPoster',
    
    # Platform Posters
    'MastodonPoster',
    'BlueskyAdapter',
    'ThreadsPoster',
    'LinkedInPoster',
    'RedditPoster',
    'DiscordPoster',
    'PixelfedAdapter',
    'LemmyAdapter',
    
    # Manager
    'UnifiedPlatformManager',
    'platform_manager',
    
    # Convenience Functions
    'post_to_platform',
    'post_to_platforms',
    'get_platform_capabilities'
]
