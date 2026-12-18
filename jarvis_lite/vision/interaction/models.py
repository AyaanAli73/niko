"""Typed authorization and action-receipt contracts for Part 8.4 screen interaction."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.vision.targeting.models import ActionLifecycleState, TargetRiskTier


@dataclass
class ExactTargetAuthorization:
    authorization_id: str
    session_id: str
    request_id: str
    target_reference: str
    requested_action: str
    target_hwnd: int
    target_identity_fingerprint: str
    approved_target_scope: str
    risk_tier: TargetRiskTier
    configuration_generation: int
    expires_at_monotonic: float
    used: bool = False
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )


@dataclass(frozen=True)
class ScreenActionReceipt:
    target_reference: str
    observation_source: str
    selected_identity_fingerprint: str
    execution_mechanism: str  # uia_invoke | browser_click | physical_click | dry_run
    preflight_status: str
    geometry_refreshed: bool
    input_submission_status: str
    expected_postcondition: str
    observed_postcondition: str
    verification_status: str  # VERIFIED | UNVERIFIED | DRY_RUN_COMPLETED | FAILED | CANCELLED
    side_effect_possible: bool
    cleanup_status: str
    lifecycle_state: ActionLifecycleState
    click_count_submitted: int = 0
    error_code: str | None = None
    error_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["lifecycle_state"] = self.lifecycle_state.value
        return d
