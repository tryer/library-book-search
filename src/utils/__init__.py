"""Utility functions."""

from typing import Optional
import re


def clean_isbn(isbn: Optional[str]) -> Optional[str]:
    """Clean ISBN string, keeping only digits and X.

    Args:
        isbn: Raw ISBN string

    Returns:
        Cleaned ISBN or None
    """
    if not isbn:
        return None
    return re.sub(r"[^0-9Xx]", "", isbn)


def is_valid_isbn(isbn: str) -> bool:
    """Validate ISBN-10 or ISBN-13.

    Args:
        isbn: ISBN string

    Returns:
        True if valid
    """
    isbn = clean_isbn(isbn)
    if not isbn:
        return False

    if len(isbn) == 10:
        return _validate_isbn10(isbn)
    elif len(isbn) == 13:
        return _validate_isbn13(isbn)

    return False


def _validate_isbn10(isbn: str) -> bool:
    """Validate ISBN-10."""
    if len(isbn) != 10:
        return False

    total = 0
    for i, char in enumerate(isbn):
        if char.upper() == 'X':
            value = 10
        elif char.isdigit():
            value = int(char)
        else:
            return False
        total += value * (10 - i)

    return total % 11 == 0


def _validate_isbn13(isbn: str) -> bool:
    """Validate ISBN-13."""
    if len(isbn) != 13 or not isbn.isdigit():
        return False

    total = 0
    for i, char in enumerate(isbn):
        value = int(char)
        total += value * (1 if i % 2 == 0 else 3)

    return total % 10 == 0


def format_chinese_number(num: int) -> str:
    """Format number in Chinese style (万 for 10000).

    Args:
        num: Number to format

    Returns:
        Formatted string
    """
    if num >= 100000000:
        return f"{num / 100000000:.1f}亿"
    elif num >= 10000:
        return f"{num / 10000:.1f}万"
    else:
        return str(num)