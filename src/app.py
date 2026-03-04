"""
delPHI Oracle - Main Application Entry Point
Wires all modules together for production use
"""

import asyncio
import os
import sys
from pathlib import Path
from typing import Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.core.config_enhanced import get_config, validate_config
from src.core.logging import logger, setup_logging
from src.core.event_bus import event_bus, EventType, publish_event
from src.core.production_utils import prod


class DelPHIApplication:
    """
    Main application class that wires all components together.
    
    Usage:
        app = DelPHIApplication()
        await app.initialize()
        await app.start()
        # ... run ...
        await app.shutdown()
    """
    
    def __init__(self, config_path: str = "config.yaml"):
        self.config_path = config_path
        self.config = None
        self.initialized = False
        self.running = False
        
        # Components
        self.scheduler = None
        self.vector_store = None
        self.nitter_client = None
        self.bluesky_client = None
        
        logger.info("DelPHI Application created")
    
    async def initialize(self):
        """Initialize all components"""
        logger.info("Initializing DelPHI Application...")
        
        # Setup logging
        setup_logging()
        
        # Load configuration
        self.config = get_config()
        
        # Validate configuration
        warnings = validate_config(self.config)
        if warnings:
            for warning in warnings:
                logger.warning(f"Config warning: {warning}")
        
        # Ensure directories exist
        self.config.ensure_directories()
        
        # Initialize components
        await self._init_components()
        
        # Register event handlers
        self._register_event_handlers()
        
        self.initialized = True
        
        # Publish initialization event
        await publish_event(
            EventType.SYSTEM_STARTUP,
            payload={"version": self.config.app_version, "config": self.config.to_dict()},
            source="application"
        )
        
        logger.info("DelPHI Application initialized successfully")
    
    async def _init_components(self):
        """Initialize all components with error handling"""
        
        # Initialize vector store (lazy loading)
        if self.config.analytics.enabled:
            try:
                from storage.vector_store import get_vector_store
                self.vector_store = get_vector_store(self.config.storage.chroma_persist_dir)
                if self.vector_store:
                    logger.info("Vector store initialized")
                else:
                    logger.warning("Vector store not available - analytics will be limited")
            except Exception as e:
                logger.error("Vector store initialization failed", error=str(e))
        
        # Initialize Nitter client
        try:
            from ingestion.nitter_client_fixed import fixed_nitter_client
            self.nitter_client = fixed_nitter_client
            logger.info("Nitter client initialized")
        except Exception as e:
            logger.error("Nitter client initialization failed", error=str(e))
        
        # Initialize Bluesky client
        if self.config.api_keys.bluesky_identifier:
            try:
                from ingestion.bluesky_client import bluesky_client
                # Login if credentials provided
                if self.config.api_keys.bluesky_password:
                    login_success = await bluesky_client.login()
                    if login_success:
                        logger.info("Bluesky client authenticated")
                    else:
                        logger.warning("Bluesky authentication failed - read-only mode")
                self.bluesky_client = bluesky_client
            except Exception as e:
                logger.error("Bluesky client initialization failed", error=str(e))
        
        # Initialize scheduler
        if self.config.scheduler.enabled:
            try:
                from agents.scheduler import scheduler
                self.scheduler = scheduler
                logger.info("Content scheduler initialized")
            except Exception as e:
                logger.error("Scheduler initialization failed", error=str(e))
    
    def _register_event_handlers(self):
        """Register global event handlers"""
        
        # Error handler for events
        async def global_event_error_handler(event, exception):
            logger.error(
                "Event processing error",
                event_type=event.type.value,
                event_id=event.id,
                error=str(exception)
            )
        
        event_bus.set_error_handler(global_event_error_handler)
        
        # System shutdown handler
        @event_bus.subscribe(EventType.SYSTEM_SHUTDOWN, lambda e: self._on_shutdown_event())
        def on_shutdown(event):
            logger.info("Shutdown event received")
    
    async def start(self):
        """Start all background services"""
        if not self.initialized:
            raise RuntimeError("Application not initialized. Call initialize() first.")
        
        logger.info("Starting DelPHI Application services...")
        
        # Start event bus
        await event_bus.start()
        logger.info("Event bus started")
        
        # Start scheduler
        if self.scheduler and self.config.scheduler.enabled:
            await self.scheduler.start_scheduler()
            logger.info("Content scheduler started")
        
        self.running = True
        
        logger.info("DelPHI Application services started")
    
    async def stop(self):
        """Stop all background services"""
        if not self.running:
            return
        
        logger.info("Stopping DelPHI Application services...")
        
        self.running = False
        
        # Publish shutdown event
        await publish_event(
            EventType.SYSTEM_SHUTDOWN,
            payload={"reason": "user_requested"},
            source="application"
        )
        
        # Stop scheduler
        if self.scheduler:
            await self.scheduler.stop_scheduler()
            logger.info("Content scheduler stopped")
        
        # Stop event bus
        await event_bus.stop()
        logger.info("Event bus stopped")
        
        # Close clients
        if self.nitter_client:
            await self.nitter_client.close()
        if self.bluesky_client:
            await self.bluesky_client.close()
        
        logger.info("DelPHI Application stopped")
    
    def _on_shutdown_event(self):
        """Handle shutdown event"""
        asyncio.create_task(self.stop())
    
    def get_status(self) -> dict:
        """Get application status"""
        return {
            "initialized": self.initialized,
            "running": self.running,
            "components": {
                "scheduler": self.scheduler is not None,
                "vector_store": self.vector_store is not None,
                "nitter_client": self.nitter_client is not None,
                "bluesky_client": self.bluesky_client is not None,
                "event_bus": event_bus._running
            },
            "config": {
                "production": self.config.production if self.config else False,
                "debug": self.config.debug if self.config else False,
                "auth_required": self.config.security.require_auth if self.config else False
            }
        }


# Global application instance
_app: Optional[DelPHIApplication] = None


def get_app() -> Optional[DelPHIApplication]:
    """Get global application instance"""
    return _app


async def create_app(config_path: str = "config.yaml") -> DelPHIApplication:
    """Create and initialize application"""
    global _app
    
    if _app is None:
        _app = DelPHIApplication(config_path)
        await _app.initialize()
    
    return _app


# Convenience functions for common operations
async def schedule_post(
    content: str,
    scheduled_time,
    platforms: list,
    **kwargs
):
    """Schedule a post"""
    app = get_app()
    if app and app.scheduler:
        return app.scheduler.schedule_post(
            content=content,
            scheduled_time=scheduled_time,
            platforms=platforms,
            **kwargs
        )
    raise RuntimeError("Scheduler not available")


async def search_content(query: str, top_k: int = 10):
    """Search content semantically"""
    from storage.vector_store import search_engine
    
    if search_engine:
        return await search_engine.search(query, top_k=top_k)
    return []


async def analyze_engagement(username: str, days: int = 30):
    """Analyze engagement for a user"""
    from processing.analytics import analytics_engine
    
    return analytics_engine.get_engagement_analytics(username=username, days=days)


# Initialize on import if run as main
if __name__ == "__main__":
    # Run application
    async def main():
        app = await create_app()
        await app.start()
        
        # Keep running
        try:
            while app.running:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            logger.info("Shutdown requested")
        finally:
            await app.stop()
    
    asyncio.run(main())
