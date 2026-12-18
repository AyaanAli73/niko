"""Typed data models for Google and YouTube search operations (Phase 03, Part 3.2)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class SearchOutcome(str, Enum):
    SEARCH_NAVIGATION_VERIFIED = "SEARCH_NAVIGATION_VERIFIED"
    SEARCH_NAVIGATION_REQUESTED = "SEARCH_NAVIGATION_REQUESTED"
    SEARCH_QUERY_MISMATCH = "SEARCH_QUERY_MISMATCH"
    SEARCH_DESTINATION_MISMATCH = "SEARCH_DESTINATION_MISMATCH"
    USER_ATTENTION_REQUIRED = "USER_ATTENTION_REQUIRED"
    SEARCH_TIMEOUT = "SEARCH_TIMEOUT"
    SEARCH_PROVIDER_UNAVAILABLE = "SEARCH_PROVIDER_UNAVAILABLE"
    SEARCH_QUERY_INVALID = "SEARCH_QUERY_INVALID"
    SEARCH_QUERY_MISSING = "SEARCH_QUERY_MISSING"
    BROWSER_UNAVAILABLE = "BROWSER_UNAVAILABLE"
    SESSION_DISCONNECTED = "SESSION_DISCONNECTED"
    PAGE_CLOSED = "PAGE_CLOSED"
    NETWORK_ERROR = "NETWORK_ERROR"
    HTTP_ERROR = "HTTP_ERROR"
    TLS_ERROR = "TLS_ERROR"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    CANCELLED = "CANCELLED"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class SearchProvider:
    """Immutable definition of an approved web search destination."""

    provider_id: str
    display_name: str
    aliases: tuple[str, ...]
    scheme: str
    canonical_host: str
    search_path: str
    query_parameter_name: str
    allowed_navigation_hosts: tuple[str, ...]
    enabled: bool = True
    supported_browser_modes: tuple[str, ...] = ("managed", "default")
    verification_policy: str = "search_destination_and_query_readback"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["aliases"] = list(self.aliases)
        d["allowed_navigation_hosts"] = list(self.allowed_navigation_hosts)
        d["supported_browser_modes"] = list(self.supported_browser_modes)
        return d


@dataclass(frozen=True)
class SearchRequest:
    """Typed search operation intent (authorization comes solely from ExecutionContext)."""

    request_id: str
    provider_id: str
    query: str
    browser_mode: str = "managed"
    browser_session_reference: str | None = None
    page_reference: str | None = None
    dry_run: bool = False
    timeout_seconds: float | None = None


@dataclass(frozen=True)
class ValidatedQuery:
    """Literal validated search text without unauthorized rewrites or encoding."""

    raw_query: str
    char_length: int
    utf8_bytes: int
    is_valid: bool = True


@dataclass(frozen=True)
class SearchVerificationResult:
    """Observed destination and decoded-query verification outcome (never inspects DOM results)."""

    outcome: SearchOutcome
    destination_match: bool
    query_match: bool
    observed_host: str | None
    observed_path: str | None
    observed_query: str | None
    user_attention_reason: str | None = None
    result_content_verified: bool = False
    error_code: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["outcome"] = self.outcome.value
        return d


@dataclass(frozen=True)
class SearchResult:
    """Structured domain outcome mapped into canonical ActionResult."""

    request_id: str
    provider_id: str
    query_reference: str
    requested_search_url: str | None
    observed_url: str | None
    observed_query: str | None
    browser_mode: str
    browser_session_id: str | None
    page_id: str | None
    http_status: int | None
    navigation_verified: bool
    query_verified: bool
    result_content_verified: bool
    outcome: SearchOutcome
    duration_ms: float
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    message: str = ""
    query_length: int = 0
    query_matched_text: str | None = None

    def to_safe_observed_state(self, *, include_sensitive_urls: bool = False) -> dict[str, Any]:
        """Serialize public/safe state while withholding raw query URLs from default logs."""
        state: dict[str, Any] = {
            "provider": self.provider_id,
            "browser_mode": self.browser_mode,
            "browser_session_id": self.browser_session_id,
            "page_id": self.page_id,
            "query_reference": self.query_reference,
            "query_length": self.query_length,
            "query_match": self.query_verified,
            "destination_match": self.navigation_verified,
            "http_status": self.http_status,
            "navigation_verified": self.navigation_verified,
            "query_verified": self.query_verified,
            "result_content_verified": False,
            "search_outcome": self.outcome.value,
        }
        if include_sensitive_urls:
            state["requested_search_url"] = self.requested_search_url
            state["observed_url"] = self.observed_url
            state["observed_query"] = self.observed_query
        return state


@dataclass
class SearchSessionState:
    """In-memory session-scoped search context (never persisted across restarts)."""

    last_requested_provider: str | None = None
    last_requested_query: str | None = None
    last_requested_mode: str | None = None
    last_requested_timestamp: str | None = None

    last_accepted_provider: str | None = None
    last_accepted_query: str | None = None
    last_accepted_mode: str | None = None
    last_accepted_url: str | None = None
    last_accepted_timestamp: str | None = None

    last_verified_provider: str | None = None
    last_verified_query: str | None = None
    last_verified_url: str | None = None
    last_verified_mode: str | None = None
    last_verified_session_id: str | None = None
    last_verified_page_id: str | None = None
    last_verified_timestamp: str | None = None

    last_outcome: str | None = None
    last_per_provider: dict[str, dict[str, Any]] = field(default_factory=dict)

    def clear(self) -> None:
        self.last_requested_provider = None
        self.last_requested_query = None
        self.last_requested_mode = None
        self.last_requested_timestamp = None
        self.last_accepted_provider = None
        self.last_accepted_query = None
        self.last_accepted_mode = None
        self.last_accepted_url = None
        self.last_accepted_timestamp = None
        self.last_verified_provider = None
        self.last_verified_query = None
        self.last_verified_url = None
        self.last_verified_mode = None
        self.last_verified_session_id = None
        self.last_verified_page_id = None
        self.last_verified_timestamp = None
        self.last_outcome = None
        self.last_per_provider.clear()

    def to_safe_summary(self, *, include_query_text: bool = True) -> dict[str, Any]:
        return {
            "has_verified_search": self.last_verified_provider is not None,
            "has_accepted_search": self.last_accepted_provider is not None,
            "last_requested_provider": self.last_requested_provider,
            "last_accepted_provider": self.last_accepted_provider,
            "last_accepted_mode": self.last_accepted_mode,
            "last_verified_provider": self.last_verified_provider,
            "last_verified_query": self.last_verified_query if include_query_text else None,
            "last_verified_mode": self.last_verified_mode,
            "last_verified_timestamp": self.last_verified_timestamp,
            "last_outcome": self.last_outcome,
            "providers_with_verified_history": sorted(self.last_per_provider.keys()),
        }
