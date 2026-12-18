"""Typed data contracts for Part 9.3 short-term conversational context."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

_SENSITIVE_PATTERN = re.compile(
    r"(?:password|passwd|secret|token|bearer|cookie|api[_-]?key|otp|cvv|pin\b|authorization)",
    re.IGNORECASE,
)


class ContextType(str, Enum):
    BROWSER_SEARCH_CONTEXT = "BROWSER_SEARCH_CONTEXT"
    BROWSER_SELECTION_CONTEXT = "BROWSER_SELECTION_CONTEXT"
    APPLICATION_CONTEXT = "APPLICATION_CONTEXT"
    CONTROL_CONTEXT = "CONTROL_CONTEXT"
    SAFE_QUERY_CONTEXT = "SAFE_QUERY_CONTEXT"
    CLARIFICATION_CONTEXT = "CLARIFICATION_CONTEXT"
    SAFE_COMPUTATION_CONTEXT = "SAFE_COMPUTATION_CONTEXT"


class ContextStatus(str, Enum):
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    INVALIDATED = "INVALIDATED"
    SUPERSEDED = "SUPERSEDED"
    CLEARED = "CLEARED"


class FollowUpCategory(str, Enum):
    INDEPENDENT_COMMAND = "INDEPENDENT_COMMAND"
    ORDINAL_FOLLOWUP = "ORDINAL_FOLLOWUP"
    RELATIVE_SELECTION_FOLLOWUP = "RELATIVE_SELECTION_FOLLOWUP"
    DEICTIC_FOLLOWUP = "DEICTIC_FOLLOWUP"
    SAFE_QUERY_REUSE = "SAFE_QUERY_REUSE"
    APPLICATION_CONTINUATION = "APPLICATION_CONTINUATION"
    CORRECTION_FOLLOWUP = "CORRECTION_FOLLOWUP"
    CLARIFICATION_RESPONSE = "CLARIFICATION_RESPONSE"
    CONTEXT_RESET = "CONTEXT_RESET"
    AMBIGUOUS_OR_UNSUPPORTED = "AMBIGUOUS_OR_UNSUPPORTED"


class ContextResolutionStatus(str, Enum):
    RESOLVED = "RESOLVED"
    NO_CONTEXT = "NO_CONTEXT"
    CONTEXT_EXPIRED = "CONTEXT_EXPIRED"
    CONTEXT_INVALID = "CONTEXT_INVALID"
    TARGET_CHANGED = "TARGET_CHANGED"
    APPLICATION_CHANGED = "APPLICATION_CHANGED"
    PAGE_CHANGED = "PAGE_CHANGED"
    SELECTION_CHANGED = "SELECTION_CHANGED"
    TARGET_NOT_FOUND = "TARGET_NOT_FOUND"
    AMBIGUOUS = "AMBIGUOUS"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    UNSUPPORTED = "UNSUPPORTED"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"
    FALLBACK_REQUIRED = "FALLBACK_REQUIRED"


def is_sensitive_text(text: str) -> bool:
    """Return True if text appears to contain secrets or credential markers."""
    if not text:
        return False
    return bool(_SENSITIVE_PATTERN.search(text))


def sanitize_label(text: str, *, max_chars: int = 160) -> str:
    """Sanitize observed labels for compact ephemeral storage (never stores secrets)."""
    cleaned = " ".join(str(text or "").split()).strip()
    if is_sensitive_text(cleaned):
        return "[REDACTED_SENSITIVE]"
    if len(cleaned) > max_chars:
        return cleaned[: max(1, max_chars - 3)] + "..."
    return cleaned


@dataclass(frozen=True)
class ResultDescriptor:
    result_id: str
    ordinal: int
    result_type: str
    display_label: str
    safe_target_descriptor: str
    result_set_id: str
    app_identity: str
    verification_provenance: str
    eligible: bool = True

    def to_safe_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VerifiedResultSet:
    result_set_id: str
    originating_context_id: str
    source_job_id: str
    app_identity: str
    browser_session_id: str
    originating_page_id: str
    verified_query: str
    observation_generation: int
    results: tuple[ResultDescriptor, ...]
    is_complete_set: bool
    created_at_monotonic: float
    expires_at_monotonic: float
    max_lifetime_monotonic: float
    selected_result_id: str | None = None
    status: ContextStatus = ContextStatus.ACTIVE

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "result_set_id": self.result_set_id,
            "originating_context_id": self.originating_context_id,
            "source_job_id": self.source_job_id,
            "app_identity": self.app_identity,
            "browser_session_id": self.browser_session_id,
            "originating_page_id": self.originating_page_id,
            "verified_query": self.verified_query,
            "observation_generation": self.observation_generation,
            "result_count": len(self.results),
            "is_complete_set": self.is_complete_set,
            "selected_result_id": self.selected_result_id,
            "status": self.status.value,
        }


@dataclass(frozen=True)
class SelectionContext:
    result_set_id: str
    selected_result_id: str
    ordinal: int
    verification_status: str
    current_target_id: str
    selected_at_monotonic: float
    lineage_page_id: str
    browser_session_id: str


@dataclass(frozen=True)
class ContextRecord:
    context_id: str
    context_type: ContextType
    source_job_id: str
    source_plan_id: str | None
    source_step_id: str | None
    created_at_monotonic: float
    last_verified_monotonic: float
    expires_at_monotonic: float
    max_lifetime_monotonic: float
    context_generation: int
    app_identity: str
    browser_session_id: str = ""
    browser_page_id: str = ""
    page_origin: str = ""
    window_id: str = ""
    window_title: str = ""
    document_generation: int = 0
    query_text: str = ""
    verification_provenance: str = ""
    status: ContextStatus = ContextStatus.ACTIVE
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ClarificationState:
    clarification_id: str
    job_id: str
    reason_code: str
    question: str
    candidate_ids: tuple[str, ...]
    context_generation: int
    expected_response_type: str
    created_at_monotonic: float
    expires_at_monotonic: float
    original_request: str


@dataclass(frozen=True)
class ParsedReference:
    category: FollowUpCategory
    ordinal: int | None = None
    is_last: bool = False
    relative_delta: int = 0
    target_type: str = ""  # video | result | tab | window | app | query | control
    destination_service: str = ""  # google | youtube | ""
    action_verb: str = ""  # open | play | close | type | search | clear | ""
    payload_text: str = ""
    negated: bool = False
    is_correction: bool = False
    is_reset: bool = False
    invalid_ordinal: bool = False
    ambiguous_reason: str = ""


@dataclass(frozen=True)
class ContextResolutionResult:
    resolution_status: ContextResolutionStatus
    source: str  # deterministic | model | none
    used_model: bool = False
    selected_context_id: str = ""
    selected_candidate_id: str = ""
    resolved_ordinal: int | None = None
    resolved_target_descriptor: ResultDescriptor | None = None
    resolved_query: str = ""
    resolved_app_identity: str = ""
    resolved_page_id: str = ""
    grounded_instruction: str = ""
    context_generation: int = 0
    requires_fresh_observation: bool = True
    requires_confirmation: bool = False
    clarification_question: str = ""
    clarification_options: tuple[str, ...] = ()
    diagnostic_message: str = ""
    elapsed_ms: float = 0.0
