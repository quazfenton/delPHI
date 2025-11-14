"""
delPHI Oracle - Utility Functions
Common helper functions
"""

from typing import Any, Dict, List
from datetime import datetime
from dateutil import parser as date_parser


def parse_date_flexible(date_str: str) -> datetime:
    """Parse date string flexibly"""
    try:
        return date_parser.parse(date_str)
    except Exception:
        raise ValueError(f"Invalid date format: {date_str}")


def truncate_text(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """Truncate text to max length"""
    if len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix


def flatten_dict(d: Dict, parent_key: str = '', sep: str = '_') -> Dict:
    """Flatten nested dictionary"""
    items = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep=sep).items())
        else:
            items.append((new_key, v))
    return dict(items)


def chunk_list(lst: List, chunk_size: int) -> List[List]:
    """Split list into chunks"""
    return [lst[i:i + chunk_size] for i in range(0, len(lst), chunk_size)]


def safe_get(d: Dict, *keys, default=None) -> Any:
    """Safely get nested dictionary value"""
    for key in keys:
        try:
            d = d[key]
        except (KeyError, TypeError, IndexError):
            return default
    return d


def format_number(num: int) -> str:
    """Format number with K/M/B suffixes"""
    if num >= 1_000_000_000:
        return f"{num / 1_000_000_000:.1f}B"
    elif num >= 1_000_000:
        return f"{num / 1_000_000:.1f}M"
    elif num >= 1_000:
        return f"{num / 1_000:.1f}K"
    return str(num)


def calculate_engagement_rate(likes: int, retweets: int, replies: int, followers: int) -> float:
    """Calculate engagement rate"""
    if followers == 0:
        return 0.0
    total_engagement = likes + retweets + replies
    return (total_engagement / followers) * 100
