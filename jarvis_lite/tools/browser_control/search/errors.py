"""Google and YouTube search error codes and exceptions (Phase 03, Part 3.2)."""

from __future__ import annotations

from jarvis_lite.tools.errors import ToolError

SEARCH_ERROR_CODES = frozenset(
    {
        "SEARCH_PROVIDER_NOT_FOUND",
        "SEARCH_PROVIDER_DISABLED",
        "SEARCH_QUERY_MISSING",
        "SEARCH_QUERY_INVALID",
        "SEARCH_QUERY_TOO_LONG",
        "SEARCH_QUERY_ENCODING_FAILED",
        "SEARCH_URL_INVALID",
        "SEARCH_DESTINATION_MISMATCH",
        "SEARCH_QUERY_MISMATCH",
        "SEARCH_CONTEXT_NOT_FOUND",
        "SEARCH_NAVIGATION_FAILED",
        "SEARCH_VERIFICATION_UNAVAILABLE",
        "SEARCH_TIMEOUT",
        "SEARCH_RATE_LIMITED",
        "SEARCH_USER_ATTENTION_REQUIRED",
        "UNSUPPORTED_COMPOUND_COMMAND",
    }
)


class SearchError(ToolError):
    """Base exception for browser search operations."""

    def __init__(self, message: str, error_code: str = "SEARCH_NAVIGATION_FAILED") -> None:
        super().__init__(message, error_code=error_code)


class SearchProviderError(SearchError):
    """Raised when provider lookup, validation, or enablement fails."""

    def __init__(self, message: str, error_code: str = "SEARCH_PROVIDER_NOT_FOUND") -> None:
        super().__init__(message, error_code=error_code)


class SearchQueryError(SearchError):
    """Raised when literal search query validation fails."""

    def __init__(self, message: str, error_code: str = "SEARCH_QUERY_INVALID") -> None:
        super().__init__(message, error_code=error_code)


class SearchUrlError(SearchError):
    """Raised when deterministic search URL construction or safety validation fails."""

    def __init__(self, message: str, error_code: str = "SEARCH_URL_INVALID") -> None:
        super().__init__(message, error_code=error_code)


class SearchVerificationError(SearchError):
    """Raised when final destination or decoded query verification fails."""

    def __init__(self, message: str, error_code: str = "SEARCH_QUERY_MISMATCH") -> None:
        super().__init__(message, error_code=error_code)


class SearchContextError(SearchError):
    """Raised when session-local search repeat/inspection lacks valid history."""

    def __init__(self, message: str, error_code: str = "SEARCH_CONTEXT_NOT_FOUND") -> None:
        super().__init__(message, error_code=error_code)
