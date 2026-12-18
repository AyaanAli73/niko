"""Typed contracts for Part 8.4 target requests, candidates, rankings, & receipts."""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from jarvis_lite.vision.models import PhysicalBounds, PrivacyClassification


class ActionLifecycleState(str, Enum):
    REQUESTED = "REQUESTED"
    DISCOVERING = "DISCOVERING"
    CANDIDATES_FOUND = "CANDIDATES_FOUND"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    TARGET_SELECTED = "TARGET_SELECTED"
    PREVIEW_READY = "PREVIEW_READY"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    AUTHORIZED = "AUTHORIZED"
    REVALIDATING = "REVALIDATING"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class TargetRiskTier(str, Enum):
    LOW_READ_ONLY = "LOW_READ_ONLY"
    LOW_HARMLESS_UI = "LOW_HARMLESS_UI"
    CONTEXT_SENSITIVE = "CONTEXT_SENSITIVE"
    HIGH_RISK_OR_UNKNOWN = "HIGH_RISK_OR_UNKNOWN"


@dataclass(frozen=True)
class TargetRequest:
    request_id: str
    session_id: str
    requested_action: str  # find | inspect | preview | click | activate
    original_target_text: str
    normalized_target_text: str
    requested_role: str = ""
    application_reference: str = ""
    window_reference: str = ""
    page_reference: str = ""
    observation_reference: str = ""
    selected_element_reference: str = ""
    scope_hint: str = ""
    language: str = "auto"
    negated: bool = False
    discovery_only: bool = False
    require_physical_click: bool = False
    deadline_monotonic: float | None = None
    cancel_event: threading.Event | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class TargetCandidate:
    candidate_id: str
    source_backend: str  # uia | browser_dom | ocr | search_result
    source_observation_id: str
    element_reference: str
    session_id: str
    target_hwnd: int = 0
    target_pid: int = 0
    target_identity_fingerprint: str = ""
    browser_page_id: str = ""
    document_identity: str = ""
    safe_name: str = ""
    control_role: str = ""
    automation_id: str = ""
    semantic_test_id: str = ""
    identity_evidence: dict[str, Any] = field(default_factory=dict)
    scope_evidence: str = ""
    supported_interactions: tuple[str, ...] = ()
    observed_bounds: PhysicalBounds | dict[str, Any] | None = None
    coordinate_space: str = "physical_screen_pixels"
    enabled_state: bool | None = None
    visibility_state: bool | None = None
    privacy_classification: PrivacyClassification = PrivacyClassification.PUBLIC_CHROME
    observed_at: str = ""
    expires_at: str = ""
    expires_at_monotonic: float = 0.0
    tier: int = 6
    score: int = 0
    ranking_evidence: tuple[str, ...] = ()
    rejection_reasons: tuple[str, ...] = ()
    supporting_ocr_refs: tuple[str, ...] = ()
    executable: bool = False

    def to_safe_dict(self) -> dict[str, Any]:
        bounds_val: Any = self.observed_bounds
        if hasattr(self.observed_bounds, "to_dict"):
            bounds_val = self.observed_bounds.to_dict()  # type: ignore[union-attr]
        return {
            "candidate_id": self.candidate_id,
            "source_backend": self.source_backend,
            "source_observation_id": self.source_observation_id,
            "element_reference": self.element_reference,
            "safe_name": self.safe_name,
            "control_role": self.control_role,
            "scope_evidence": self.scope_evidence,
            "supported_interactions": list(self.supported_interactions),
            "observed_bounds": bounds_val,
            "coordinate_space": self.coordinate_space,
            "enabled_state": self.enabled_state,
            "visibility_state": self.visibility_state,
            "privacy_classification": self.privacy_classification.value,
            "tier": self.tier,
            "score": self.score,
            "ranking_evidence": list(self.ranking_evidence),
            "rejection_reasons": list(self.rejection_reasons),
            "supporting_ocr_refs": list(self.supporting_ocr_refs),
            "executable": self.executable,
        }


@dataclass(frozen=True)
class SelectedTargetRecord:
    target_reference: str
    session_id: str
    original_observation_id: str
    original_element_reference: str
    source_backend: str
    approved_target_scope: str
    target_identity_fingerprint: str
    target_hwnd: int = 0
    target_pid: int = 0
    browser_page_id: str = ""
    document_identity: str = ""
    requested_action: str = "click"
    risk_tier: TargetRiskTier = TargetRiskTier.HIGH_RISK_OR_UNKNOWN
    expected_effect: str = ""
    observation_generation: int = 1
    configuration_generation: int = 1
    observed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    expires_at: str = ""
    expires_at_monotonic: float = 0.0
    candidate: TargetCandidate | None = None

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "target_reference": self.target_reference,
            "session_id": self.session_id,
            "original_observation_id": self.original_observation_id,
            "original_element_reference": self.original_element_reference,
            "source_backend": self.source_backend,
            "approved_target_scope": self.approved_target_scope,
            "target_identity_fingerprint": self.target_identity_fingerprint,
            "requested_action": self.requested_action,
            "risk_tier": self.risk_tier.value,
            "expected_effect": self.expected_effect,
            "observed_at": self.observed_at,
            "expires_at": self.expires_at,
            "candidate": self.candidate.to_safe_dict() if self.candidate else None,
        }


@dataclass(frozen=True)
class TargetDiscoveryResult:
    request: TargetRequest
    lifecycle_state: ActionLifecycleState
    candidates: tuple[TargetCandidate, ...] = ()
    rejected_candidates: tuple[TargetCandidate, ...] = ()
    selected_target: SelectedTargetRecord | None = None
    clarification_needed: bool = False
    clarification_message: str = ""
    clarification_snapshot_id: str = ""
    error_code: str | None = None
    error_message: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request.request_id,
            "requested_action": self.request.requested_action,
            "normalized_target_text": self.request.normalized_target_text,
            "lifecycle_state": self.lifecycle_state.value,
            "candidates": [c.to_safe_dict() for c in self.candidates],
            "rejected_count": len(self.rejected_candidates),
            "selected_target": self.selected_target.to_safe_dict() if self.selected_target else None,
            "clarification_needed": self.clarification_needed,
            "clarification_message": self.clarification_message,
            "clarification_snapshot_id": self.clarification_snapshot_id,
            "error_code": self.error_code,
            "error_message": self.error_message,
        }


@dataclass(frozen=True)
class ActionPreview:
    target_reference: str
    requested_action: str
    target_application: str
    target_control: str
    target_scope: str
    source_backend: str
    expected_effect: str
    risk_tier: TargetRiskTier
    verification_method: str
    limitations: tuple[str, ...] = ()
    confirmation_required: bool = True

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["risk_tier"] = self.risk_tier.value
        d["limitations"] = list(self.limitations)
        return d
