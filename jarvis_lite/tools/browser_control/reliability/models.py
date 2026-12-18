"""Typed data contracts for Part 3.5 network observations, failures, stages, recovery, and handover."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class ConnectivityClassification(str, Enum):
    UNKNOWN = "UNKNOWN"
    NO_ACTIVE_INTERFACE = "NO_ACTIVE_INTERFACE"
    LOCAL_NETWORK_AVAILABLE = "LOCAL_NETWORK_AVAILABLE"
    INTERNET_REACHABLE_FOR_TESTED_DESTINATION = "INTERNET_REACHABLE_FOR_TESTED_DESTINATION"
    INTERNET_UNAVAILABLE_LIKELY = "INTERNET_UNAVAILABLE_LIKELY"
    DESTINATION_UNREACHABLE = "DESTINATION_UNREACHABLE"
    DNS_FAILURE = "DNS_FAILURE"
    TLS_FAILURE = "TLS_FAILURE"
    PROXY_RESTRICTION = "PROXY_RESTRICTION"
    CAPTIVE_PORTAL_SUSPECTED = "CAPTIVE_PORTAL_SUSPECTED"


class FailureCategory(str, Enum):
    REQUEST_VALIDATION = "REQUEST_VALIDATION"
    PERMISSION = "PERMISSION"
    RESOURCE = "RESOURCE"
    DEPENDENCY = "DEPENDENCY"
    NETWORK = "NETWORK"
    DNS = "DNS"
    TRANSPORT = "TRANSPORT"
    TLS = "TLS"
    HTTP = "HTTP"
    BROWSER_LIFECYCLE = "BROWSER_LIFECYCLE"
    PAGE_LIFECYCLE = "PAGE_LIFECYCLE"
    ACCESS_RESTRICTION = "ACCESS_RESTRICTION"
    PAGE_LAYOUT = "PAGE_LAYOUT"
    RESULT_SELECTION = "RESULT_SELECTION"
    MEDIA = "MEDIA"
    TIMEOUT = "TIMEOUT"
    CANCELLATION = "CANCELLATION"
    VERIFICATION = "VERIFICATION"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    UNKNOWN = "UNKNOWN"


class OperationStage(str, Enum):
    REQUEST_RECEIVED = "REQUEST_RECEIVED"
    VALIDATED = "VALIDATED"
    AUTHORIZED = "AUTHORIZED"
    RESOURCE_ADMITTED = "RESOURCE_ADMITTED"
    BROWSER_RESOLVED = "BROWSER_RESOLVED"
    PAGE_RESOLVED = "PAGE_RESOLVED"
    PRE_MUTATION = "PRE_MUTATION"
    MUTATION_SUBMITTED = "MUTATION_SUBMITTED"
    NAVIGATION_OBSERVED = "NAVIGATION_OBSERVED"
    RESULT_SELECTED = "RESULT_SELECTED"
    MEDIA_PLAY_REQUESTED = "MEDIA_PLAY_REQUESTED"
    VERIFICATION_STARTED = "VERIFICATION_STARTED"
    VERIFIED = "VERIFIED"
    CLEANUP = "CLEANUP"
    COMPLETED = "COMPLETED"


class PageStateClassification(str, Enum):
    SUPPORTED_SEARCH_PAGE = "SUPPORTED_SEARCH_PAGE"
    SUPPORTED_VIDEO_PAGE = "SUPPORTED_VIDEO_PAGE"
    SUPPORTED_ORDINARY_PAGE = "SUPPORTED_ORDINARY_PAGE"
    EMPTY_RESULTS_CONFIRMED = "EMPTY_RESULTS_CONFIRMED"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    CAPTCHA_OR_CHALLENGE = "CAPTCHA_OR_CHALLENGE"
    ACCESS_FORBIDDEN = "ACCESS_FORBIDDEN"
    RATE_LIMITED = "RATE_LIMITED"
    CONTENT_UNAVAILABLE = "CONTENT_UNAVAILABLE"
    BROWSER_SECURITY_WARNING = "BROWSER_SECURITY_WARNING"
    BROWSER_ERROR_PAGE = "BROWSER_ERROR_PAGE"
    LAYOUT_UNRECOGNIZED = "LAYOUT_UNRECOGNIZED"
    LOADING = "LOADING"
    UNKNOWN = "UNKNOWN"


class RecoveryDecisionType(str, Enum):
    RETURN_FAILURE = "RETURN_FAILURE"
    REINSPECT_STATE = "REINSPECT_STATE"
    RETRY_READ_ONLY = "RETRY_READ_ONLY"
    REQUEST_USER_ATTENTION = "REQUEST_USER_ATTENTION"
    REQUIRE_NEW_SESSION = "REQUIRE_NEW_SESSION"
    REQUIRE_NEW_USER_COMMAND = "REQUIRE_NEW_USER_COMMAND"
    DEFER_RESOURCE_LIMIT = "DEFER_RESOURCE_LIMIT"
    STOP_CANCELLED = "STOP_CANCELLED"
    RETURN_PARTIAL_RESULT = "RETURN_PARTIAL_RESULT"


class HandoverState(str, Enum):
    USER_ATTENTION_REQUIRED = "USER_ATTENTION_REQUIRED"
    WAITING_FOR_MANUAL_ACTION = "WAITING_FOR_MANUAL_ACTION"
    EXPIRED = "EXPIRED"
    INVALIDATED = "INVALIDATED"
    RESOLVED = "RESOLVED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class NetworkObservation:
    """Privacy-safe local and destination-specific network observation."""

    observed_at: str
    interface_availability: str
    active_interface_count: int
    has_non_loopback: bool
    loopback_only: bool
    local_network_state: str
    destination_host: str | None
    dns_state: str
    transport_state: str
    tls_state: str
    http_state: str
    connectivity_classification: ConnectivityClassification
    confidence: str  # HIGH, MEDIUM, LOW
    evidence: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    scope: str = "local_only"  # local_only, passive_browser, explicit_probe
    probe_executed: bool = False
    cached: bool = False
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["connectivity_classification"] = self.connectivity_classification.value
        d["evidence"] = list(self.evidence)
        d["warnings"] = list(self.warnings)
        return d


@dataclass(frozen=True)
class FailureEvidence:
    """Typed, privacy-sanitized evidence explaining how a browser failure was observed."""

    evidence_type: str
    source: str
    observed_at: str
    code: str | None = None
    http_status: int | None = None
    exception_type: str | None = None
    page_classification: str | None = None
    browser_connected: bool | None = None
    page_closed: bool | None = None
    navigation_generation: int | None = None
    operation_stage: str | None = None
    sanitized_details: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BrowserFailure:
    """Internal classified failure contract feeding recovery policy and ActionResult formatting."""

    failure_id: str
    request_id: str
    tool_id: str
    category: FailureCategory
    error_code: str
    operation_stage: OperationStage
    confidence: str  # HIGH, MEDIUM, LOW
    evidence: tuple[FailureEvidence, ...]
    retryable: bool
    requires_user_attention: bool
    side_effect_possible: bool
    recovery_options: tuple[str, ...]
    safe_message: str
    observed_at: str
    http_status: int | None = None
    retry_after_seconds: int | None = None
    partial_state: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["category"] = self.category.value
        d["operation_stage"] = self.operation_stage.value
        d["evidence"] = [e.to_dict() for e in self.evidence]
        d["recovery_options"] = list(self.recovery_options)
        return d


@dataclass(frozen=True)
class RecoveryDecision:
    """Safe, bounded recovery policy output evaluated after failure classification."""

    decision: RecoveryDecisionType
    eligible: bool
    reason_code: str
    permitted_attempts: int
    remaining_deadline_ms: float | None
    requires_user_authorization: bool
    requires_target_revalidation: bool
    recovery_guidance: str
    mutation_replay_blocked: bool = True

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["decision"] = self.decision.value
        return d


@dataclass(frozen=True)
class ManualHandover:
    """Explicit manual user handover record preserving target page context safely."""

    handover_id: str
    session_id: str | None
    page_id: str | None
    navigation_generation: int
    original_request_id: str
    reason_code: str
    safe_message: str
    created_at: str
    expires_at_monotonic: float
    state: HandoverState = HandoverState.WAITING_FOR_MANUAL_ACTION

    def to_dict(self) -> dict[str, Any]:
        return {
            "handover_id": self.handover_id,
            "session_id": self.session_id,
            "page_id": self.page_id,
            "navigation_generation": self.navigation_generation,
            "original_request_id": self.original_request_id,
            "reason_code": self.reason_code,
            "safe_message": self.safe_message,
            "created_at": self.created_at,
            "state": self.state.value,
        }
