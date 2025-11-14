"""
Tests for core modules
"""

import pytest
from src.core.utils import (
    truncate_text,
    flatten_dict,
    chunk_list,
    format_number,
    calculate_engagement_rate
)


def test_truncate_text():
    """Test text truncation"""
    text = "This is a long text that needs to be truncated"
    result = truncate_text(text, max_length=20)
    assert len(result) <= 20
    assert result.endswith("...")


def test_flatten_dict():
    """Test dictionary flattening"""
    nested = {"a": {"b": {"c": 1}}, "d": 2}
    flat = flatten_dict(nested)
    assert flat == {"a_b_c": 1, "d": 2}


def test_chunk_list():
    """Test list chunking"""
    lst = list(range(10))
    chunks = chunk_list(lst, 3)
    assert len(chunks) == 4
    assert chunks[0] == [0, 1, 2]


def test_format_number():
    """Test number formatting"""
    assert format_number(500) == "500"
    assert format_number(1500) == "1.5K"
    assert format_number(1500000) == "1.5M"
    assert format_number(1500000000) == "1.5B"


def test_calculate_engagement_rate():
    """Test engagement rate calculation"""
    rate = calculate_engagement_rate(100, 50, 25, 1000)
    assert rate == 17.5
    
    # Test zero followers
    rate = calculate_engagement_rate(100, 50, 25, 0)
    assert rate == 0.0
