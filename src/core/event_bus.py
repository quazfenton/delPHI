"""
delPHI Oracle - Event Bus
Event-driven architecture for decoupled communication between modules
"""

import asyncio
from typing import Callable, Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime
import time
import json
import hashlib

from ..core.logging import logger


class EventType(Enum):
    """Standard event types"""
    # Content events
    POST_FETCHED = "post:fetched"
    POST_CREATED = "post:created"
    POST_UPDATED = "post:updated"
    POST_DELETED = "post:deleted"
    
    # Profile events
    PROFILE_FETCHED = "profile:fetched"
    PROFILE_UPDATED = "profile:updated"
    PROFILE_SNAPSHOT = "profile:snapshot"
    
    # Aggregation events
    AGGREGATION_STARTED = "aggregation:started"
    AGGREGATION_COMPLETED = "aggregation:completed"
    AGGREGATION_FAILED = "aggregation:failed"
    
    # Content processing events
    CONTENT_REWORDED = "content:reworded"
    CONTENT_INDEXED = "content:indexed"
    CONTENT_ANALYZED = "content:analyzed"
    
    # Trigger events
    TRIGGER_FIRED = "trigger:fired"
    TRIGGER_CREATED = "trigger:created"
    TRIGGER_DISABLED = "trigger:disabled"
    
    # Scheduling events
    POST_SCHEDULED = "post:scheduled"
    POST_PUBLISHED = "post:published"
    POST_FAILED = "post:failed"
    
    # Anomaly events
    ANOMALY_DETECTED = "anomaly:detected"
    SENTIMENT_SPIKE = "sentiment:spike"
    ENGAGEMENT_SPIKE = "engagement:spike"
    
    # RSS events
    RSS_FEED_ADDED = "rss:feed_added"
    RSS_ITEM_FETCHED = "rss:item_fetched"
    RSS_NEW_ITEM = "rss:new_item"
    
    # System events
    SYSTEM_STARTUP = "system:startup"
    SYSTEM_SHUTDOWN = "system:shutdown"
    ERROR_OCCURRED = "system:error"
    
    # Custom events
    CUSTOM = "custom:event"


@dataclass
class Event:
    """
    Event object for pub/sub system.
    
    Attributes:
        type: Event type
        payload: Event data
        source: Module that published the event
        timestamp: When event was created
        id: Unique event ID
        correlation_id: For tracing related events
        metadata: Additional metadata
    """
    type: EventType
    payload: Dict[str, Any]
    source: str = "unknown"
    timestamp: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: hashlib.sha256(
        f"{time.time()}:{id(object())}".encode()
    ).hexdigest()[:16])
    correlation_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict:
        """Convert to dict for serialization"""
        return {
            'id': self.id,
            'type': self.type.value,
            'payload': self.payload,
            'source': self.source,
            'timestamp': self.timestamp,
            'correlation_id': self.correlation_id,
            'metadata': self.metadata
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'Event':
        """Create from dict"""
        return cls(
            type=EventType(data['type']),
            payload=data['payload'],
            source=data.get('source', 'unknown'),
            timestamp=data.get('timestamp', time.time()),
            id=data.get('id'),
            correlation_id=data.get('correlation_id'),
            metadata=data.get('metadata', {})
        )


@dataclass
class Subscription:
    """Event subscription"""
    event_type: EventType
    handler: Callable
    name: str = ""
    priority: int = 0  # Higher = executed first
    filter_fn: Optional[Callable[[Event], bool]] = None
    once: bool = False  # Unsubscribe after first event


class EventBus:
    """
    Event bus for pub/sub communication.
    
    Features:
    - Async event handling
    - Priority-based execution
    - Event filtering
    - One-time subscriptions
    - Event history
    - Error handling
    - Global error handler
    """
    
    def __init__(self, history_size: int = 1000):
        self._subscribers: Dict[EventType, List[Subscription]] = {}
        self._event_history: List[Event] = []
        self._history_size = history_size
        self._running = True
        self._event_queue: asyncio.Queue = asyncio.Queue()
        self._processing_task: Optional[asyncio.Task] = None
        self._error_handler: Optional[Callable[[Event, Exception], None]] = None
        
        logger.info("Event bus initialized", history_size=history_size)
    
    def set_error_handler(self, handler: Callable[[Event, Exception], None]):
        """
        Set global error handler for event processing.
        
        Args:
            handler: Async function that takes (event, exception)
        """
        self._error_handler = handler
        logger.info("Global error handler registered")
    
    def subscribe(
        self,
        event_type: EventType,
        handler: Callable,
        name: Optional[str] = None,
        priority: int = 0,
        filter_fn: Optional[Callable[[Event], bool]] = None,
        once: bool = False
    ):
        """
        Subscribe to an event type.
        
        Args:
            event_type: Type of event to subscribe to
            handler: Async function to handle event
            name: Subscription name for logging
            priority: Execution priority (higher = first)
            filter_fn: Optional filter function
            once: Unsubscribe after first event
        """
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        
        subscription = Subscription(
            event_type=event_type,
            handler=handler,
            name=name or handler.__name__,
            priority=priority,
            filter_fn=filter_fn,
            once=once
        )
        
        # Insert sorted by priority (descending)
        subscribers = self._subscribers[event_type]
        insert_idx = 0
        for i, sub in enumerate(subscribers):
            if sub.priority < priority:
                insert_idx = i
                break
            insert_idx = i + 1
        
        subscribers.insert(insert_idx, subscription)
        
        logger.debug("Subscription added",
                    event_type=event_type.value,
                    handler=name or handler.__name__,
                    priority=priority)
    
    def unsubscribe(self, event_type: EventType, handler: Callable):
        """Unsubscribe from event type"""
        if event_type in self._subscribers:
            self._subscribers[event_type] = [
                sub for sub in self._subscribers[event_type]
                if sub.handler != handler
            ]
            
            logger.debug("Subscription removed",
                        event_type=event_type.value,
                        handler=handler.__name__)
    
    async def publish(self, event: Event):
        """
        Publish event to all subscribers.
        
        Args:
            event: Event to publish
        """
        # Add to history
        self._add_to_history(event)
        
        # Queue for processing
        await self._event_queue.put(event)
        
        logger.debug("Event published",
                    event_type=event.type.value,
                    event_id=event.id,
                    source=event.source)
    
    async def publish_sync(self, event: Event):
        """Publish and process immediately (blocking)"""
        self._add_to_history(event)
        await self._process_event(event)
    
    def _add_to_history(self, event: Event):
        """Add event to history with size limit"""
        self._event_history.append(event)
        
        # Trim history if needed
        if len(self._event_history) > self._history_size:
            self._event_history = self._event_history[-self._history_size:]
    
    async def _process_event(self, event: Event):
        """Process event by calling all subscribers"""
        event_type = event.type
        
        if event_type not in self._subscribers:
            return
        
        # Get subscribers (copy to allow modification during iteration)
        subscribers = self._subscribers[event_type].copy()
        
        if not subscribers:
            return
        
        logger.debug("Processing event",
                    event_type=event_type.value,
                    subscriber_count=len(subscribers))
        
        # Call handlers in priority order
        tasks = []
        to_remove = []
        
        for i, subscription in enumerate(subscribers):
            # Apply filter if present
            if subscription.filter_fn and not subscription.filter_fn(event):
                continue
            
            try:
                # Execute handler
                if asyncio.iscoroutinefunction(subscription.handler):
                    task = asyncio.create_task(
                        self._execute_handler(subscription, event)
                    )
                    tasks.append(task)
                else:
                    # Sync handler - run in executor
                    loop = asyncio.get_event_loop()
                    task = loop.run_in_executor(
                        None,
                        lambda s=subscription, e=event: s.handler(e)
                    )
                    tasks.append(task)
                
                # Mark one-time subscriptions for removal
                if subscription.once:
                    to_remove.append((event_type, subscription))
                    
            except Exception as e:
                logger.error("Handler execution failed",
                           subscription=subscription.name,
                           error=str(e))
        
        # Wait for all handlers to complete
        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Log errors
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.error("Event handler error",
                               handler=subscribers[i].name,
                               error=str(result))
        
        # Remove one-time subscriptions
        for event_type, subscription in to_remove:
            if event_type in self._subscribers:
                self._subscribers[event_type].remove(subscription)
    
    async def _execute_handler(self, subscription: Subscription, event: Event):
        """Execute handler with timeout and error handling"""
        try:
            await asyncio.wait_for(
                subscription.handler(event),
                timeout=30.0  # 30 second timeout
            )
        except asyncio.TimeoutError:
            logger.error("Handler timeout",
                        subscription=subscription.name,
                        timeout=30.0)
            if self._error_handler:
                await self._error_handler(event, asyncio.TimeoutError("Handler timeout"))
        except Exception as e:
            logger.error("Handler execution failed",
                        subscription=subscription.name,
                        error=str(e))
            if self._error_handler:
                await self._error_handler(event, e)
    
    async def _process_queue(self):
        """Background queue processor"""
        logger.info("Event queue processor started")
        
        while self._running:
            try:
                # Wait for event with timeout
                try:
                    event = await asyncio.wait_for(
                        self._event_queue.get(),
                        timeout=1.0
                    )
                except asyncio.TimeoutError:
                    continue
                
                # Process event
                await self._process_event(event)
                
                # Mark as done
                self._event_queue.task_done()
                
            except Exception as e:
                logger.error("Queue processing error", error=str(e))
        
        logger.info("Event queue processor stopped")
    
    async def start(self):
        """Start background processor"""
        if self._processing_task:
            logger.warning("Event bus already running")
            return
        
        self._running = True
        self._processing_task = asyncio.create_task(self._process_queue())
        
        # Publish system startup event
        await self.publish(Event(
            type=EventType.SYSTEM_STARTUP,
            payload={"timestamp": datetime.utcnow().isoformat()},
            source="event_bus"
        ))
        
        logger.info("Event bus started")
    
    async def stop(self):
        """Stop background processor"""
        if not self._running:
            return
        
        self._running = False
        
        # Publish shutdown event
        await self.publish(Event(
            type=EventType.SYSTEM_SHUTDOWN,
            payload={"timestamp": datetime.utcnow().isoformat()},
            source="event_bus"
        ))
        
        # Wait for queue to drain
        if self._processing_task:
            await self._event_queue.join()
            self._processing_task.cancel()
            try:
                await self._processing_task
            except asyncio.CancelledError:
                pass
        
        logger.info("Event bus stopped")
    
    def get_history(
        self,
        event_type: Optional[EventType] = None,
        limit: int = 100
    ) -> List[Event]:
        """Get event history"""
        if event_type:
            filtered = [
                e for e in self._event_history
                if e.type == event_type
            ]
            return filtered[-limit:]
        
        return self._event_history[-limit:]
    
    def get_stats(self) -> Dict[str, Any]:
        """Get event bus statistics"""
        subscriber_counts = {
            et.value: len(subs)
            for et, subs in self._subscribers.items()
        }
        
        return {
            "total_events": len(self._event_history),
            "event_types": len(self._subscribers),
            "subscribers": subscriber_counts,
            "queue_size": self._event_queue.qsize(),
            "running": self._running
        }


# Global event bus instance
event_bus = EventBus()


# Decorator for easy subscription
def on_event(event_type: EventType, **kwargs):
    """
    Decorator for event subscription.
    
    Example:
        @on_event(EventType.POST_FETCHED)
        async def handle_post_fetched(event: Event):
            print(f"Post fetched: {event.payload}")
    """
    def decorator(handler: Callable):
        event_bus.subscribe(event_type, handler, **kwargs)
        return handler
    return decorator


# Convenience functions for publishing events
async def publish_event(
    event_type: EventType,
    payload: Dict,
    source: str = "unknown",
    **kwargs
):
    """Publish an event"""
    event = Event(
        type=event_type,
        payload=payload,
        source=source,
        **kwargs
    )
    await event_bus.publish(event)


def publish_event_sync(
    event_type: EventType,
    payload: Dict,
    source: str = "unknown",
    **kwargs
):
    """Publish event synchronously"""
    event = Event(
        type=event_type,
        payload=payload,
        source=source,
        **kwargs
    )
    asyncio.create_task(event_bus.publish(event))


# Initialize on module load
logger.info("Event bus module loaded")
