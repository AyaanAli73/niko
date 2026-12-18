"""Typed immutable contracts for Part 8.5 post-action state verification."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ExpectationKind(str, Enum):
    WINDOW_PRESENT = "WINDOW_PRESENT"
    WINDOW_CLOSED = "WINDOW_CLOSED"
    WINDOW_FOREGROUND = "WINDOW_FOREGROUND"
    WINDOW_STATE_CHANGED = "WINDOW_STATE_CHANGED"
    DIALOG_OPENED = "DIALOG_OPENED"
    DIALOG_CLOSED = "DIALOG_CLOSED"
    PAGE_URL_MATCHES = "PAGE_URL_MATCHES"
    PAGE_DOCUMENT_CHANGED = "PAGE_DOCUMENT_CHANGED"
    CONTROL_PRESENT = "CONTROL_PRESENT"
    CONTROL_REMOVED = "CONTROL_REMOVED"
    CONTROL_ENABLED = "CONTROL_ENABLED"
    CONTROL_DISABLED = "CONTROL_DISABLED"
    CONTROL_CHECKED = "CONTROL_CHECKED"
    CONTROL_SELECTED = "CONTROL_SELECTED"
    CONTROL_EXPANDED = "CONTROL_EXPANDED"
    SAFE_LABEL_CHANGED = "SAFE_LABEL_CHANGED"
    APPROVED_TEXT_VISIBLE = "APPROVED_TEXT_VISIBLE"
    TRUSTED_OPERATION_RECEIPT = "TRUSTED_OPERATION_RECEIPT"


class ComparisonOperator(str, Enum):
    EQUALS = "EQUALS"
    NOT_EQUALS = "NOT_EQUALS"
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    BOOLEAN_EQUALS = "BOOLEAN_EQUALS"
    INTEGER_EQUALS = "INTEGER_EQUALS"
    ENUM_EQUALS = "ENUM_EQUALS"
    APPROVED_URL_MATCH = "APPROVED_URL_MATCH"
    TRUSTED_IDENTITY_MATCH = "TRUSTED_IDENTITY_MATCH"


class UrlComparisonMode(str, Enum):
    EXACT = "EXACT"
    APPROVED_ORIGIN_AND_PATH = "APPROVED_ORIGIN_AND_PATH"
    TRUSTED_PROVIDER_CANONICAL_ID = "TRUSTED_PROVIDER_CANONICAL_ID"
    APPROVED_REDIRECT_CHAIN = "APPROVED_REDIRECT_CHAIN"


class ComparisonStatus(str, Enum):
    MATCH = "MATCH"
    MISMATCH = "MISMATCH"
    UNKNOWN = "UNKNOWN"
    STALE = "STALE"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"
    UNSUPPORTED = "UNSUPPORTED"


class BackendQualificationStatus(str, Enum):
    IMPLEMENTED = "IMPLEMENTED"
    OPERATIONALLY_VERIFIED = "OPERATIONALLY_VERIFIED"
    VERIFICATION_PENDING = "VERIFICATION_PENDING"
    DISABLED = "DISABLED"
    INCOMPATIBLE = "INCOMPATIBLE"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class ExpectedState:
    expectation_id: str
    request_id: str
    session_id: str
    action_id: str
    target_identity: str
    expectation_kind: ExpectationKind
    expected_value: Any
    comparison_operator: ComparisonOperator
    approved_observation_scope: str
    required_backend: str  # uia | browser_dom | ocr | window | receipt
    mandatory: bool = True
    url_mode: UrlComparisonMode = UrlComparisonMode.APPROVED_ORIGIN_AND_PATH
    deadline_monotonic: float | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["expectation_kind"] = self.expectation_kind.value
        d["comparison_operator"] = self.comparison_operator.value
        d["url_mode"] = self.url_mode.value
        return d


@dataclass(frozen=True)
class VerificationEvidenceRecord:
    evidence_id: str
    expectation_id: str
    observation_id: str
    source_backend: str
    target_identity: str
    observed_property: str
    observed_value: Any
    observation_timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    freshness_status: str = "FRESH"  # FRESH | STALE
    identity_status: str = "VERIFIED"  # VERIFIED | MISMATCH | UNKNOWN
    comparison_status: ComparisonStatus = ComparisonStatus.UNKNOWN
    privacy_status: str = "ALLOWED"  # ALLOWED | OUT_OF_SCOPE | RESTRICTED
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["comparison_status"] = self.comparison_status.value
        d["warnings"] = list(self.warnings)
        return d


@dataclass(frozen=True)
class VerificationResult:
    request_id: str
    action_id: str
    status: str  # VERIFIED | ALREADY_IN_REQUESTED_STATE | UNVERIFIED | PARTIALLY_EXECUTED | TIMEOUT | CANCELLED | UNSUPPORTED | TARGET_CHANGED | FAILED
    expected_postconditions: tuple[str, ...] = ()
    satisfied_postconditions: tuple[str, ...] = ()
    unsatisfied_postconditions: tuple[str, ...] = ()
    unknown_postconditions: tuple[str, ...] = ()
    evidence: tuple[VerificationEvidenceRecord, ...] = ()
    observation_attempts: int = 0
    elapsed_ms: float = 0.0
    side_effect_possible: bool = False
    cleanup_status: str = "CLEAN"
    dependent_state_established: bool = False
    manual_takeover_required: bool = False
    error_code: str | None = None
    error_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "action_id": self.action_id,
            "status": self.status,
            "expected_postconditions": list(self.expected_postconditions),
            "satisfied_postconditions": list(self.satisfied_postconditions),
            "unsatisfied_postconditions": list(self.unsatisfied_postconditions),
            "unknown_postconditions": list(self.unknown_postconditions),
            "evidence": [e.to_dict() for e in self.evidence],
            "observation_attempts": self.observation_attempts,
            "elapsed_ms": self.elapsed_ms,
            "side_effect_possible": self.side_effect_possible,
            "cleanup_status": self.cleanup_status,
            "dependent_state_established": self.dependent_state_established,
            "manual_takeover_required": self.manual_takeover_required,
            "error_code": self.error_code,
            "error_message": self.error_message,
        }
