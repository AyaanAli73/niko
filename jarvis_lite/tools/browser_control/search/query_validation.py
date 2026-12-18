"""Literal search query validation preserving Unicode, case, and special characters."""

from __future__ import annotations

import re

from jarvis_lite.tools.browser_control.search.errors import SearchQueryError
from jarvis_lite.tools.browser_control.search.models import ValidatedQuery

DEFAULT_MAX_QUERY_LENGTH = 300
DEFAULT_MAX_QUERY_BYTES = 1200

# Reject null bytes, ASCII C0 control characters, DEL, and Unicode C1 controls
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def validate_search_query(
    query: str,
    *,
    max_length: int = DEFAULT_MAX_QUERY_LENGTH,
    max_utf8_bytes: int = DEFAULT_MAX_QUERY_BYTES,
) -> ValidatedQuery:
    """Validate literal user search query without modifying casing, punctuation, or encoding."""
    if not isinstance(query, str):
        raise SearchQueryError(
            "Search query must be a string.",
            error_code="SEARCH_QUERY_INVALID",
        )

    if "\x00" in query:
        raise SearchQueryError(
            "Search query cannot contain embedded null bytes.",
            error_code="SEARCH_QUERY_INVALID",
        )

    if _CONTROL_CHAR_RE.search(query):
        raise SearchQueryError(
            "Search query contains unsupported control characters or line breaks.",
            error_code="SEARCH_QUERY_INVALID",
        )

    trimmed = query.strip()
    if not trimmed:
        raise SearchQueryError(
            "Search query cannot be empty or whitespace-only.",
            error_code="SEARCH_QUERY_MISSING",
        )

    char_len = len(trimmed)
    if char_len > max_length:
        raise SearchQueryError(
            f"Search query length ({char_len}) exceeds maximum limit of {max_length} characters without truncation.",
            error_code="SEARCH_QUERY_TOO_LONG",
        )

    try:
        utf8_bytes = len(trimmed.encode("utf-8", errors="strict"))
    except UnicodeEncodeError as exc:
        raise SearchQueryError(
            f"Search query contains malformed Unicode surrogate code points: {exc}",
            error_code="SEARCH_QUERY_INVALID",
        ) from exc

    if utf8_bytes > max_utf8_bytes:
        raise SearchQueryError(
            f"Search query UTF-8 payload ({utf8_bytes} bytes) exceeds {max_utf8_bytes} byte limit without truncation.",
            error_code="SEARCH_QUERY_TOO_LONG",
        )

    return ValidatedQuery(
        raw_query=trimmed,
        char_length=char_len,
        utf8_bytes=utf8_bytes,
        is_valid=True,
    )
