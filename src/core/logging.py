"""
delPHI Oracle - Advanced Logging and Error Handling
Provides structured logging, error tracking, and performance monitoring
"""

import logging
import structlog
import sys
import traceback
from typing import Any, Dict, Optional, Callable
from pathlib import Path
from datetime import datetime
from functools import wraps
import time
import asyncio
from contextlib import asynccontextmanager

from .config import config

# Custom Exception Classes
class DelPHIError(Exception):
    """Base exception for delPHI Oracle"""
    def __init__(self, message: str, code: int = 500, details: Optional[Dict] = None):
        self.message = message
        self.code = code
        self.details = details or {}
        super().__init__(message)

class IngestionError(DelPHIError):
    """Error during data ingestion"""
    pass

class ProcessingError(DelPHIError):
    """Error during data processing"""
    pass

class StorageError(DelPHIError):
    """Error during storage operations"""
    pass

class IntegrationError(DelPHIError):
    """Error with external integrations"""
    pass

class RateLimitError(DelPHIError):
    """Rate limit exceeded"""
    def __init__(self, message: str = "Rate limit exceeded", retry_after: int = 60):
        super().__init__(message, code=429)
        self.retry_after = retry_after

# Configure structured logging
def setup_logging():
    """Configure structured logging with JSON output"""
    
    # Ensure log directory exists
    log_file = Path(config.monitoring.logging["file"])
    log_file.parent.mkdir(parents=True, exist_ok=True)
    
    # Configure structlog
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.JSONRenderer() if config.monitoring.logging["format"] == "json" 
            else structlog.dev.ConsoleRenderer()
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    
    # Configure standard logging
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, config.monitoring.logging["level"].upper())
    )
    
    # Add file handler
    file_handler = logging.FileHandler(log_file)
    file_handler.setLevel(logging.INFO)
    logging.getLogger().addHandler(file_handler)

# Initialize logging
setup_logging()
logger = structlog.get_logger()

# Performance monitoring decorator
def monitor_performance(operation_name: str):
    """Decorator to monitor function performance"""
    def decorator(func: Callable):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            start_time = time.time()
            operation_logger = logger.bind(operation=operation_name)
            
            try:
                operation_logger.info("Operation started", args_count=len(args), kwargs_keys=list(kwargs.keys()))
                result = await func(*args, **kwargs)
                duration = time.time() - start_time
                operation_logger.info("Operation completed", duration=duration, success=True)
                return result
            except Exception as e:
                duration = time.time() - start_time
                operation_logger.error("Operation failed", 
                                     duration=duration, 
                                     error=str(e), 
                                     error_type=type(e).__name__,
                                     traceback=traceback.format_exc())
                raise
        
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            start_time = time.time()
            operation_logger = logger.bind(operation=operation_name)
            
            try:
                operation_logger.info("Operation started", args_count=len(args), kwargs_keys=list(kwargs.keys()))
                result = func(*args, **kwargs)
                duration = time.time() - start_time
                operation_logger.info("Operation completed", duration=duration, success=True)
                return result
            except Exception as e:
                duration = time.time() - start_time
                operation_logger.error("Operation failed", 
                                     duration=duration, 
                                     error=str(e), 
                                     error_type=type(e).__name__,
                                     traceback=traceback.format_exc())
                raise
        
        return async_wrapper if asyncio.iscoroutinefunction(func) else sync_wrapper
    return decorator

# Retry decorator with exponential backoff
def retry_with_backoff(max_attempts: int = 3, base_delay: float = 1.0, max_delay: float = 60.0):
    """Decorator for retrying operations with exponential backoff"""
    def decorator(func: Callable):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            last_exception = None
            
            for attempt in range(max_attempts):
                try:
                    return await func(*args, **kwargs)
                except RateLimitError as e:
                    if attempt == max_attempts - 1:
                        raise
                    delay = min(e.retry_after, max_delay)
                    logger.warning("Rate limit hit, retrying", 
                                 attempt=attempt + 1, 
                                 delay=delay,
                                 retry_after=e.retry_after)
                    await asyncio.sleep(delay)
                    last_exception = e
                except Exception as e:
                    if attempt == max_attempts - 1:
                        raise
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    logger.warning("Operation failed, retrying", 
                                 attempt=attempt + 1, 
                                 delay=delay,
                                 error=str(e))
                    await asyncio.sleep(delay)
                    last_exception = e
            
            raise last_exception
        
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            last_exception = None
            
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except RateLimitError as e:
                    if attempt == max_attempts - 1:
                        raise
                    delay = min(e.retry_after, max_delay)
                    logger.warning("Rate limit hit, retrying", 
                                 attempt=attempt + 1, 
                                 delay=delay,
                                 retry_after=e.retry_after)
                    time.sleep(delay)
                    last_exception = e
                except Exception as e:
                    if attempt == max_attempts - 1:
                        raise
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    logger.warning("Operation failed, retrying", 
                                 attempt=attempt + 1, 
                                 delay=delay,
                                 error=str(e))
                    time.sleep(delay)
                    last_exception = e
            
            raise last_exception
        
        return async_wrapper if asyncio.iscoroutinefunction(func) else sync_wrapper
    return decorator

# Context manager for operation logging
@asynccontextmanager
async def log_operation(operation_name: str, **context):
    """Context manager for logging operations with automatic error handling"""
    start_time = time.time()
    operation_logger = logger.bind(operation=operation_name, **context)
    
    try:
        operation_logger.info("Operation started")
        yield operation_logger
        duration = time.time() - start_time
        operation_logger.info("Operation completed successfully", duration=duration)
    except Exception as e:
        duration = time.time() - start_time
        operation_logger.error("Operation failed", 
                             duration=duration,
                             error=str(e),
                             error_type=type(e).__name__)
        raise

# Error aggregation for batch operations
class ErrorAggregator:
    """Collect and report errors from batch operations"""
    
    def __init__(self, operation_name: str):
        self.operation_name = operation_name
        self.errors = []
        self.success_count = 0
        self.start_time = time.time()
    
    def add_success(self):
        """Record a successful operation"""
        self.success_count += 1
    
    def add_error(self, error: Exception, context: Optional[Dict] = None):
        """Record an error with context"""
        self.errors.append({
            "error": str(error),
            "error_type": type(error).__name__,
            "context": context or {},
            "timestamp": datetime.utcnow().isoformat()
        })
    
    def report(self):
        """Generate final report of batch operation"""
        duration = time.time() - self.start_time
        total_operations = self.success_count + len(self.errors)
        success_rate = self.success_count / total_operations if total_operations > 0 else 0
        
        report_data = {
            "operation": self.operation_name,
            "duration": duration,
            "total_operations": total_operations,
            "success_count": self.success_count,
            "error_count": len(self.errors),
            "success_rate": success_rate,
            "errors": self.errors[:10]  # Limit to first 10 errors
        }
        
        if len(self.errors) > 0:
            logger.warning("Batch operation completed with errors", **report_data)
        else:
            logger.info("Batch operation completed successfully", **report_data)
        
        return report_data

# Utility functions
def log_config_loaded():
    """Log configuration loading"""
    logger.info("Configuration loaded", 
                app_name=config.app["name"],
                version=config.app["version"],
                debug=config.app["debug"],
                nitter_instances=len(config.nitter.instances),
                integrations_enabled=sum(1 for platform in ["mastodon", "pixelfed", "lemmy", "invidious", "teddit"] 
                                       if getattr(config.integrations, platform)["enabled"]))

def sanitize_for_logging(data: Any, max_length: int = 100) -> Any:
    """Sanitize data for safe logging (remove PII, truncate long strings)"""
    if isinstance(data, str):
        if len(data) > max_length:
            return data[:max_length] + "..."
        return data
    elif isinstance(data, dict):
        sanitized = {}
        for key, value in data.items():
            # Skip potential PII fields
            if key.lower() in ["password", "token", "key", "secret", "email", "phone"]:
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = sanitize_for_logging(value, max_length)
        return sanitized
    elif isinstance(data, list):
        return [sanitize_for_logging(item, max_length) for item in data[:10]]  # Limit list size
    else:
        return data
