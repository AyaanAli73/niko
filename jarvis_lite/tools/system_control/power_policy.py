"""Security policy and single-use session confirmation for restricted OS power actions."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from jarvis_lite.tools.system_control.errors import (
    SystemConfirmationError,
    SystemPermissionError,
)
from jarvis_lite.tools.system_control.models import SystemControlOperation

POWER_OPERATIONS = frozenset(
    {
        SystemControlOperation.POWER_LOCK,
        SystemControlOperation.POWER_SLEEP,
        SystemControlOperation.POWER_HIBERNATE,
        SystemControlOperation.POWER_SHUTDOWN,
        SystemControlOperation.POWER_RESTART,
        SystemControlOperation.POWER_SIGN_OUT,
    }
)

DISRUPTIVE_EFFECTS = {
    SystemControlOperation.POWER_LOCK: "Locks the active Windows desktop session immediately.",
    SystemControlOperation.POWER_SLEEP: "Suspends Windows to sleep; network/active jobs may pause.",
    SystemControlOperation.POWER_HIBERNATE: "Saves state to disk and powers off Windows.",
    SystemControlOperation.POWER_SHUTDOWN: "Shutting down may close applications and interrupt unsaved work.",
    SystemControlOperation.POWER_RESTART: "Restarting Windows will close applications and interrupt unsaved work.",
    SystemControlOperation.POWER_SIGN_OUT: "Signing out will close all running applications and lose unsaved state.",
}


@dataclass(frozen=True)
class PowerPolicyEvaluation:
    operation: SystemControlOperation
    allowed: bool
    power_enabled: bool
    operation_permitted: bool
    confirmation_required: bool
    reason: str
    error_code: str | None = None
    disruptive_summary: str = ""


@dataclass
class PendingPowerConfirmation:
    confirmation_id: str
    session_id: str
    operation: SystemControlOperation
    created_monotonic: float
    expires_monotonic: float
    consumed: bool = False
    rejected: bool = False


class PowerConfirmationManager:
    """Isolated single-use, session-bound, action-bound confirmation manager for power ops."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 20.0,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = max(5.0, ttl_seconds)
        self._clock = clock_fn
        self._pending: dict[str, PendingPowerConfirmation] = {}
        self._latest_id: str | None = None

    def create(self, *, session_id: str, operation: SystemControlOperation) -> PendingPowerConfirmation:
        if not session_id:
            raise SystemConfirmationError("A valid interactive session is required for power confirmations.", "SESSION_REQUIRED")
        now = self._clock()
        cid = str(uuid.uuid4())
        entry = PendingPowerConfirmation(
            confirmation_id=cid,
            session_id=session_id,
            operation=operation,
            created_monotonic=now,
            expires_monotonic=now + self._ttl,
        )
        self._pending[cid] = entry
        self._latest_id = cid
        return entry

    def get_active(self, *, session_id: str) -> PendingPowerConfirmation | None:
        if not self._latest_id:
            return None
        entry = self._pending.get(self._latest_id)
        if entry is None or entry.consumed or entry.rejected:
            return None
        if not session_id or entry.session_id != session_id:
            return None
        if self._clock() > entry.expires_monotonic:
            return None
        return entry

    def reject(self, *, confirmation_id: str | None = None, session_id: str = "") -> bool:
        cid = confirmation_id or self._latest_id
        if not cid or cid not in self._pending:
            return False
        entry = self._pending[cid]
        if session_id and entry.session_id != session_id:
            return False
        entry.rejected = True
        return True

    def consume(
        self,
        *,
        confirmation_id: str,
        session_id: str,
        expected_operation: SystemControlOperation,
    ) -> PendingPowerConfirmation:
        if not session_id:
            raise SystemConfirmationError("Session ID is required to consume power confirmation.", "SESSION_REQUIRED")
        entry = self._pending.get(confirmation_id)
        if entry is None:
            raise SystemConfirmationError("No matching power confirmation exists.", "MISSING_CONFIRMATION")
        if entry.consumed:
            raise SystemConfirmationError("Power confirmation has already been used.", "CONFIRMATION_REUSED")
        if entry.rejected:
            raise SystemConfirmationError("Power confirmation was rejected by the user.", "CONFIRMATION_REJECTED")
        if entry.session_id != session_id:
            raise SystemConfirmationError("Cross-session power confirmation is forbidden.", "CONFIRMATION_SESSION_MISMATCH")
        if self._clock() > entry.expires_monotonic:
            raise SystemConfirmationError("Power confirmation expired; request the operation again.", "CONFIRMATION_EXPIRED")
        if entry.operation != expected_operation:
            raise SystemConfirmationError(
                f"Confirmation is bound to '{entry.operation.value}', not '{expected_operation.value}'.",
                "CONFIRMATION_MISMATCH",
            )
        entry.consumed = True
        return entry


def evaluate_power_policy(
    operation: SystemControlOperation,
    *,
    power_enabled: bool = False,
    allow_lock: bool = False,
    allow_sleep: bool = False,
    allow_hibernate: bool = False,
    allow_shutdown: bool = False,
    allow_restart: bool = False,
    allow_sign_out: bool = False,
    allow_system_shutdown_security: bool = False,
    require_confirmation: bool = True,
    allow_force_actions: bool = False,
    force_requested: bool = False,
) -> PowerPolicyEvaluation:
    """Enforce default-disabled power security policy and mandatory confirmation."""
    if operation not in POWER_OPERATIONS:
        raise SystemPermissionError(f"Unsupported power operation '{operation}'.", "UNSUPPORTED_OPERATION")

    summary = DISRUPTIVE_EFFECTS[operation]
    if force_requested or allow_force_actions:
        return PowerPolicyEvaluation(
            operation=operation,
            allowed=False,
            power_enabled=power_enabled,
            operation_permitted=False,
            confirmation_required=True,
            reason="Forced OS power termination/close flags are strictly prohibited.",
            error_code="FORCE_ACTION_FORBIDDEN",
            disruptive_summary=summary,
        )

    if not power_enabled:
        op_name = operation.value.replace("POWER_", "").lower()
        return PowerPolicyEvaluation(
            operation=operation,
            allowed=False,
            power_enabled=False,
            operation_permitted=False,
            confirmation_required=True,
            reason=f"Sir, {op_name} abhi security configuration mein disabled hai.",
            error_code="FEATURE_DISABLED",
            disruptive_summary=summary,
        )

    flag_map = {
        SystemControlOperation.POWER_LOCK: allow_lock,
        SystemControlOperation.POWER_SLEEP: allow_sleep,
        SystemControlOperation.POWER_HIBERNATE: allow_hibernate,
        SystemControlOperation.POWER_SHUTDOWN: allow_shutdown and allow_system_shutdown_security,
        SystemControlOperation.POWER_RESTART: allow_restart and allow_system_shutdown_security,
        SystemControlOperation.POWER_SIGN_OUT: allow_sign_out and allow_system_shutdown_security,
    }
    op_ok = bool(flag_map.get(operation, False))
    if not op_ok:
        op_name = operation.value.replace("POWER_", "").lower()
        return PowerPolicyEvaluation(
            operation=operation,
            allowed=False,
            power_enabled=True,
            operation_permitted=False,
            confirmation_required=True,
            reason=f"Sir, {op_name} operation abhi security policy mein permitted nahi hai.",
            error_code="PERMISSION_DENIED",
            disruptive_summary=summary,
        )

    if not require_confirmation:
        return PowerPolicyEvaluation(
            operation=operation,
            allowed=False,
            power_enabled=True,
            operation_permitted=True,
            confirmation_required=True,
            reason="Power operations cannot execute without mandatory per-action confirmation.",
            error_code="SECURITY_POLICY_VIOLATION",
            disruptive_summary=summary,
        )

    return PowerPolicyEvaluation(
        operation=operation,
        allowed=True,
        power_enabled=True,
        operation_permitted=True,
        confirmation_required=True,
        reason="Permitted only with valid single-use session confirmation.",
        disruptive_summary=summary,
    )
