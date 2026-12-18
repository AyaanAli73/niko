"""Google and YouTube search package (Phase 03, Part 3.2)."""

from jarvis_lite.tools.browser_control.search.errors import (
    SEARCH_ERROR_CODES,
    SearchContextError,
    SearchError,
    SearchProviderError,
    SearchQueryError,
    SearchUrlError,
    SearchVerificationError,
)
from jarvis_lite.tools.browser_control.search.models import (
    SearchOutcome,
    SearchProvider,
    SearchRequest,
    SearchResult,
    SearchSessionState,
    SearchVerificationResult,
    ValidatedQuery,
)
from jarvis_lite.tools.browser_control.search.providers import (
    BUILTIN_PROVIDERS,
    GOOGLE_PROVIDER,
    YOUTUBE_PROVIDER,
    SearchProviderRegistry,
)
from jarvis_lite.tools.browser_control.search.query_validation import validate_search_query
from jarvis_lite.tools.browser_control.search.search_parser import (
    SearchParseResult,
    parse_search_command,
)
from jarvis_lite.tools.browser_control.search.search_service import SearchToolService
from jarvis_lite.tools.browser_control.search.search_state import SearchSessionStateManager
from jarvis_lite.tools.browser_control.search.search_verification import (
    verify_search_navigation,
)
from jarvis_lite.tools.browser_control.search.url_builder import (
    build_search_url,
    verify_encoded_roundtrip,
)

__all__ = [
    "BUILTIN_PROVIDERS",
    "GOOGLE_PROVIDER",
    "SEARCH_ERROR_CODES",
    "SearchContextError",
    "SearchError",
    "SearchOutcome",
    "SearchParseResult",
    "SearchProvider",
    "SearchProviderError",
    "SearchProviderRegistry",
    "SearchQueryError",
    "SearchRequest",
    "SearchResult",
    "SearchSessionState",
    "SearchSessionStateManager",
    "SearchToolService",
    "SearchUrlError",
    "SearchVerificationError",
    "SearchVerificationResult",
    "ValidatedQuery",
    "YOUTUBE_PROVIDER",
    "build_search_url",
    "parse_search_command",
    "validate_search_query",
    "verify_encoded_roundtrip",
    "verify_search_navigation",
]
