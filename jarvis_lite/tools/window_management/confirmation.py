"""Single-use, target-bound, expiring confirmation manager for graceful window close."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from jarvis_lite.tools.window_management.errors import WindowConfirmationError
from jarvis_lite.tools.window_management.models import (
    TargetIdentitySnapshot,
    WindowOperation,
)


@dataclass
class PendingConfirmation:
    """Single-use confirmation bound to one pending operation and target window."""

    confirmation_id: str
    session_id: str
    operation: WindowOperation
    identity: TargetIdentitySnapshot
    app_id: str | None
    display_name: str
    target_reference: str
    reason: str
    created_monotonic: float
    expires_monotonic: float
    consumed: bool = False
    rejected: bool = False


class ConfirmationManager:
    """Manages single-use, session-bound confirmations with expiration."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 30.0,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = max(5.0, ttl_seconds)
        self._clock = clock_fn
        self._pending: dict[str, PendingConfirmation] = {}
        self._latest_id: str | None = None

    def create_pending(
        self,
        *,
        session_id: str,
        operation: WindowOperation,
        identity: TargetIdentitySnapshot,
        app_id: str | None,
        display_name: str,
        target_reference: str,
        reason: str,
    ) -> PendingConfirmation:
        now = self._clock()
        cid = str(uuid.uuid4())
        entry = PendingConfirmation(
            confirmation_id=cid,
            session_id=session_id,
            operation=operation,
            identity=identity,
            app_id=app_id,
            display_name=display_name,
            target_reference=target_reference,
            reason=reason,
            created_monotonic=now,
            expires_monotonic=now + self._ttl,
        )
        self._pending[cid] = entry
        self._latest_id = cid
        return entry

    def get_active_pending(self, session_id: str = "") -> PendingConfirmation | None:
        if not self._latest_id:
            return None
        entry = self._pending.get(self._latest_id)
        if entry is None or entry.consumed or entry.rejected:
            return None
        if session_id and entry.session_id and entry.session_id != session_id:
            return None
        if self._clock() > entry.expires_monotonic:
            return None
        return entry

    def consume_approval(
        self,
        *,
        confirmation_id: str | None = None,
        session_id: str = "",
        expected_hwnd: int | None = None,
    ) -> PendingConfirmation:
        cid = confirmation_id or self._latest_id
        if not cid or cid not in self._pending:
            raise WindowConfirmationError(
                "No pending confirmation found.", "NO_PENDING_CONFIRMATION"
            )
        entry = self._pending[cid]
        if entry.consumed:
            raise WindowConfirmationError(
                "This confirmation has already been used.", "CONFIRMATION_ALREADY_USED"
            )
        if entry.rejected:
            raise WindowConfirmationError(
                "This confirmation was already cancelled.", "CONFIRMATION_REJECTED"
            )
        if session_id and entry.session_id and entry.session_id != session_id:
            raise WindowConfirmationError(
                "Confirmation belongs to another session.", "SESSION_MISMATCH"
            )
        if self._clock() > entry.expires_monotonic:
            raise WindowConfirmationError(
                "Confirmation has expired. Please issue the close command again.",
                "CONFIRMATION_EXPIRED",
            )
        if expected_hwnd is not None and entry.identity.native_handle != expected_hwnd:
            raise WindowConfirmationError(
                "Confirmation target does not match the requested window.",
                "CONFIRMATION_TARGET_MISMATCH",
            )
        entry.consumed = True
        return entry

    def reject_pending(self, confirmation_id: str | None = None) -> PendingConfirmation:
        cid = confirmation_id or self._latest_id
        if not cid or cid not in self._pending:
            raise WindowConfirmationError(
                "No pending confirmation to cancel.", "NO_PENDING_CONFIRMATION"
            )
        entry = self._pending[cid]
        entry.rejected = True
        return entry
