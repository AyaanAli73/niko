"""Single-use exact-target authorization store (Part 8.4)."""

from __future__ import annotations

import threading
import time
import uuid
from typing import Callable

from jarvis_lite.vision.interaction.models import ExactTargetAuthorization
from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.models import SelectedTargetRecord


class ExactTargetAuthorizationStore:
    """Binds one-time user confirmation to exact target identity, action, and generation."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = max(1.0, float(ttl_seconds))
        self._clock = clock
        self._lock = threading.RLock()
        self._auths: dict[str, ExactTargetAuthorization] = {}

    def issue(
        self,
        *,
        record: SelectedTargetRecord,
        request_id: str = "",
    ) -> ExactTargetAuthorization:
        now = self._clock()
        ttl = self._ttl_seconds
        if record.expires_at_monotonic > 0.0:
            ttl = min(ttl, max(0.5, record.expires_at_monotonic - now))
        auth_id = f"auth-{uuid.uuid4().hex[:10]}"
        auth = ExactTargetAuthorization(
            authorization_id=auth_id,
            session_id=record.session_id,
            request_id=request_id or f"req-{uuid.uuid4().hex[:8]}",
            target_reference=record.target_reference,
            requested_action=record.requested_action,
            target_hwnd=record.target_hwnd,
            target_identity_fingerprint=record.target_identity_fingerprint,
            approved_target_scope=record.approved_target_scope,
            risk_tier=record.risk_tier,
            configuration_generation=record.configuration_generation,
            expires_at_monotonic=now + ttl,
        )
        with self._lock:
            self._auths[auth_id] = auth
        return auth

    def validate_and_consume(
        self,
        *,
        authorization_id: str,
        session_id: str,
        record: SelectedTargetRecord,
        requested_action: str,
    ) -> ExactTargetAuthorization:
        with self._lock:
            auth = self._auths.get(authorization_id)
            if auth is None:
                raise ScreenTargetingError("CONFIRMATION_REQUIRED", "Missing or unknown exact-target confirmation.")
            if auth.session_id != session_id:
                raise ScreenTargetingError("PERMISSION_DENIED", "Confirmation belongs to another session.")
            if auth.used:
                raise ScreenTargetingError("CONFIRMATION_EXPIRED", "Confirmation was already consumed.")
            if self._clock() > auth.expires_at_monotonic:
                raise ScreenTargetingError("CONFIRMATION_EXPIRED", "Exact-target confirmation has expired.")
            if auth.target_reference != record.target_reference:
                raise ScreenTargetingError("TARGET_CHANGED", "Confirmation does not match the selected target reference.")
            if auth.target_identity_fingerprint and record.target_identity_fingerprint:
                if auth.target_identity_fingerprint != record.target_identity_fingerprint:
                    raise ScreenTargetingError("TARGET_CHANGED", "Target identity changed after confirmation.")
            if auth.target_hwnd and record.target_hwnd and auth.target_hwnd != record.target_hwnd:
                raise ScreenTargetingError("TARGET_CHANGED", "Target window HWND changed after confirmation.")
            if auth.configuration_generation != record.configuration_generation:
                raise ScreenTargetingError("CONFIRMATION_EXPIRED", "Configuration changed after confirmation.")
            if auth.requested_action != requested_action and not (
                auth.requested_action in {"click", "activate"} and requested_action in {"click", "activate"}
            ):
                raise ScreenTargetingError("PERMISSION_DENIED", "Confirmation does not match requested action.")
            auth.used = True
            return auth

    def clear_session(self, session_id: str) -> int:
        with self._lock:
            keys = [k for k, v in self._auths.items() if v.session_id == session_id]
            for k in keys:
                self._auths.pop(k, None)
            return len(keys)
