"""
delPHI Oracle - Production Hardening & Edge Case Handling
Comprehensive fixes for edge cases, error handling, and production readiness
"""

import asyncio
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import json

from ..core.logging import logger


class ProductionHardening:
    """
    Production hardening utilities for edge cases and error handling.
    """
    
    @staticmethod
    async def retry_with_exponential_backoff(
        func,
        max_retries: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        exceptions: tuple = (Exception,)
    ):
        """
        Retry function with exponential backoff.
        
        Args:
            func: Async function to retry
            max_retries: Maximum number of retries
            base_delay: Base delay between retries in seconds
            max_delay: Maximum delay between retries
            exceptions: Tuple of exceptions to catch
        
        Returns:
            Result from func
        
        Raises:
            Last exception if all retries fail
        """
        last_exception = None
        
        for attempt in range(max_retries):
            try:
                return await func()
            except exceptions as e:
                last_exception = e
                
                if attempt == max_retries - 1:
                    raise
                
                # Calculate delay with exponential backoff and jitter
                import random
                delay = min(base_delay * (2 ** attempt), max_delay)
                jitter = random.uniform(0, delay * 0.1)
                
                logger.warning(
                    "Operation failed, retrying",
                    attempt=attempt + 1,
                    max_retries=max_retries,
                    delay=delay + jitter,
                    error=str(e)
                )
                
                await asyncio.sleep(delay + jitter)
        
        raise last_exception
    
    @staticmethod
    def safe_parse_number(value: str, default: float = 0.0) -> float:
        """
        Safely parse string to number, handling K/M suffixes.
        
        Args:
            value: String value to parse (e.g., "1.5K", "2M", "100")
            default: Default value if parsing fails
        
        Returns:
            Parsed number or default
        """
        if not value:
            return default
        
        try:
            value = value.strip().upper()
            
            # Handle K (thousands) and M (millions) suffixes
            if value.endswith('K'):
                return float(value[:-1].replace(',', '')) * 1000
            elif value.endswith('M'):
                return float(value[:-1].replace(',', '')) * 1000000
            elif value.endswith('B'):
                return float(value[:-1].replace(',', '')) * 1000000000
            else:
                return float(value.replace(',', ''))
                
        except (ValueError, TypeError):
            return default
    
    @staticmethod
    def safe_divide(numerator: float, denominator: float, default: float = 0.0) -> float:
        """
        Safe division that handles zero denominators.

        Args:
            numerator: Numerator value
            denominator: Denominator value
            default: Default value if division fails
        
        Returns:
            Result of division or default value
        """
        if denominator == 0:
            return default
        return numerator / denominator
    
    @staticmethod
    def safe_get(data: Dict, *keys, default=None):
        """
        Safely get nested dictionary values.
        
        Args:
            data: Dictionary to access
            *keys: Keys to traverse
            default: Default value if key not found
        
        Returns:
            Value at nested key path or default
        """
        result = data
        for key in keys:
            if isinstance(result, dict):
                result = result.get(key, default)
            elif isinstance(result, list) and isinstance(key, int):
                try:
                    result = result[key]
                except (IndexError, TypeError):
                    return default
            else:
                return default
        return result
    
    @staticmethod
    def validate_url(url: str) -> bool:
        """
        Validate URL format.
        
        Args:
            url: URL string to validate
        
        Returns:
            True if valid URL format
        """
        import re
        pattern = r'^https?://[^\s/$.?#].[^\s]*$'
        return bool(re.match(pattern, url))
    
    @staticmethod
    def sanitize_string(text: str, max_length: int = 10000) -> str:
        """
        Sanitize string for safe processing.
        
        Args:
            text: Input text
            max_length: Maximum allowed length
        
        Returns:
            Sanitized text
        """
        if not text:
            return ""
        
        # Truncate if too long
        if len(text) > max_length:
            text = text[:max_length]
        
        # Remove null bytes
        text = text.replace('\x00', '')
        
        # Normalize whitespace
        import re
        text = re.sub(r'\s+', ' ', text)
        
        return text.strip()
    
    @staticmethod
    async def timeout_after(
        coro,
        timeout: float,
        default=None,
        timeout_exception: Exception = None
    ):
        """
        Execute coroutine with timeout.
        
        Args:
            coro: Coroutine to execute
            timeout: Timeout in seconds
            default: Default value if timeout occurs
            timeout_exception: Exception to raise on timeout (optional)
        
        Returns:
            Result from coro or default
        
        Raises:
            asyncio.TimeoutError if timeout occurs and no default provided
        """
        try:
            return await asyncio.wait_for(coro, timeout=timeout)
        except asyncio.TimeoutError:
            if timeout_exception:
                raise timeout_exception
            return default
    
    @staticmethod
    def batch_iterable(items: List, batch_size: int):
        """
        Iterate over items in batches.
        
        Args:
            items: List of items
            batch_size: Size of each batch
        
        Yields:
            Batches of items
        """
        for i in range(0, len(items), batch_size):
            yield items[i:i + batch_size]
    
    @staticmethod
    def ensure_list(value: Any) -> List:
        """
        Ensure value is a list.
        
        Args:
            value: Value to convert to list
        
        Returns:
            List containing value(s)
        """
        if value is None:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, (tuple, set)):
            return list(value)
        return [value]
    
    @staticmethod
    def parse_datetime(dt_string: str, default: Optional[datetime] = None) -> Optional[datetime]:
        """
        Parse datetime string with fallback.
        
        Args:
            dt_string: ISO format datetime string
            default: Default value if parsing fails
        
        Returns:
            Parsed datetime or default
        """
        if not dt_string:
            return default
        
        try:
            # Handle various ISO formats
            if dt_string.endswith('Z'):
                dt_string = dt_string[:-1] + '+00:00'
            return datetime.fromisoformat(dt_string)
        except (ValueError, TypeError):
            logger.warning("Failed to parse datetime", dt_string=dt_string)
            return default
    
    @staticmethod
    def clamp(value: float, min_val: float, max_val: float) -> float:
        """
        Clamp value between min and max.
        
        Args:
            value: Value to clamp
            min_val: Minimum value
            max_val: Maximum value
        
        Returns:
            Clamped value
        """
        return max(min_val, min(max_val, value))
    
    @staticmethod
    def safe_json_loads(text: str, default: Any = None) -> Any:
        """
        Safely parse JSON string.
        
        Args:
            text: JSON string
            default: Default value if parsing fails
        
        Returns:
            Parsed JSON or default
        """
        if not text:
            return default
        
        try:
            return json.loads(text)
        except (json.JSONDecodeError, TypeError):
            logger.debug("Failed to parse JSON", text_length=len(text) if text else 0)
            return default


# Global instance for convenience
prod = ProductionHardening()


# Decorator for automatic retry
def retry_on_failure(
    max_retries: int = 3,
    delay: float = 1.0,
    exceptions: tuple = (Exception,)
):
    """
    Decorator for automatic retry on failure.
    
    Args:
        max_retries: Maximum number of retries
        delay: Base delay between retries
        exceptions: Tuple of exceptions to catch
    """
    def decorator(func):
        async def wrapper(*args, **kwargs):
            return await ProductionHardening.retry_with_exponential_backoff(
                lambda: func(*args, **kwargs),
                max_retries=max_retries,
                base_delay=delay,
                exceptions=exceptions
            )
        return wrapper
    return decorator


# Decorator for timeout
def timeout(seconds: float, default=None):
    """
    Decorator for function timeout.
    
    Args:
        seconds: Timeout in seconds
        default: Default value on timeout
    """
    def decorator(func):
        async def wrapper(*args, **kwargs):
            return await ProductionHardening.timeout_after(
                func(*args, **kwargs),
                timeout=seconds,
                default=default
            )
        return wrapper
    return decorator


logger.info("Production hardening utilities loaded")
