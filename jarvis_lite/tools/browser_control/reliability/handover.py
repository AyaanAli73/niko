"""Session-bound manual user handover manager (login, consent, CAPTCHA, TLS warning)."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.tools.browser_control.reliability.models import (
    HandoverState,
    ManualHandover,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ManualHandoverManager:
    """Tracks temporary manual user-attention handovers bound strictly to session and page."""

    def __init__(self, *, clock_fn: Any = None) -> None:
        self._clock = clock_fn or time.monotonic
        self._lock = threading.RLock()
        self._active: ManualHandover | None = None

    def create_handover(
        self,
        *,
        session_id: str | None,
        page_id: str | None,
        navigation_generation: int,
        original_request_id: str,
        reason_code: str,
        safe_message: str,
        expiry_seconds: int = 300,
    ) -> ManualHandover:
        with self._lock:
            h = ManualHandover(
                handover_id=f"hnd_{uuid.uuid4().hex[:10]}",
                session_id=session_id,
                page_id=page_id,
                navigation_generation=navigation_generation,
                original_request_id=original_request_id,
                reason_code=reason_code,
                safe_message=safe_message,
                created_at=_utc_now_iso(),
                expires_at_monotonic=self._clock() + max(30, int(expiry_seconds)),
                state=HandoverState.WAITING_FOR_MANUAL_ACTION,
            )
            self._active = h
            return h

    def current(
        self,
        *,
        session_id: str | None = None,
        page_id: str | None = None,
    ) -> ManualHandover | None:
        with self._lock:
            h = self._active
            if h is None:
                return None
            if h.state in {HandoverState.WAITING_FOR_MANUAL_ACTION, HandoverState.USER_ATTENTION_REQUIRED}:
                if self._clock() > h.expires_at_monotonic:
                    self._active = ManualHandover(**{**h.__dict__, "state": HandoverState.EXPIRED})
                elif session_id is not None and h.session_id != session_id:
                    self._active = ManualHandover(**{**h.__dict__, "state": HandoverState.INVALIDATED})
                elif page_id is not None and h.page_id is not None and h.page_id != page_id:
                    self._active = ManualHandover(**{**h.__dict__, "state": HandoverState.INVALIDATED})
            return self._active

    def invalidate_for_session(self, session_id: str | None = None) -> ManualHandover | None:
        with self._lock:
            h = self._active
            if h is None:
                return None
            if (session_id is None or h.session_id == session_id) and h.state == HandoverState.WAITING_FOR_MANUAL_ACTION:
                self._active = ManualHandover(**{**h.__dict__, "state": HandoverState.INVALIDATED})
            return self._active

    def mark_cancelled(self) -> ManualHandover | None:
        with self._lock:
            h = self._active
            if h is not None and h.state == HandoverState.WAITING_FOR_MANUAL_ACTION:
                self._active = ManualHandover(**{**h.__dict__, "state": HandoverState.CANCELLED})
            return self._active

    def resolve_for_reinspection(self, *, session_id: str | None) -> ManualHandover | None:
        with self._lock:
            h = self.current(session_id=session_id)
            if h is None:
                return None
            if h.state == HandoverState.WAITING_FOR_MANUAL_ACTION:
                self._active = ManualHandover(**{**h.__dict__, "state": HandoverState.RESOLVED})
            return self._active
