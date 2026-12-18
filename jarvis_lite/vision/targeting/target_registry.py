"""Session-bound T001.. target selection registry with strict TTL and generation checks."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable

from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.models import (
    SelectedTargetRecord,
    TargetCandidate,
    TargetRiskTier,
)


class TargetReferenceRegistry:
    """In-memory session-bound store for selected T001.. target references."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = max(1.0, float(ttl_seconds))
        self._clock = clock
        self._lock = threading.RLock()
        self._counter = 0
        self._by_session: dict[str, dict[str, SelectedTargetRecord]] = {}

    def register_selection(
        self,
        *,
        session_id: str,
        candidate: TargetCandidate,
        requested_action: str,
        risk_tier: TargetRiskTier,
        expected_effect: str = "",
        observation_generation: int = 1,
        configuration_generation: int = 1,
    ) -> SelectedTargetRecord:
        now_mono = self._clock()
        ttl = self._ttl_seconds
        if candidate.expires_at_monotonic > 0.0:
            remaining_source = max(0.5, candidate.expires_at_monotonic - now_mono)
            ttl = min(ttl, remaining_source)
        expires_mono = now_mono + ttl
        expires_iso = (datetime.now(timezone.utc) + timedelta(seconds=ttl)).isoformat(timespec="seconds")

        with self._lock:
            self._counter += 1
            ref_id = f"T{self._counter:03d}"
            record = SelectedTargetRecord(
                target_reference=ref_id,
                session_id=session_id,
                original_observation_id=candidate.source_observation_id,
                original_element_reference=candidate.element_reference,
                source_backend=candidate.source_backend,
                approved_target_scope=candidate.scope_evidence or candidate.source_backend,
                target_identity_fingerprint=candidate.target_identity_fingerprint or candidate.document_identity,
                target_hwnd=candidate.target_hwnd,
                target_pid=candidate.target_pid,
                browser_page_id=candidate.browser_page_id,
                document_identity=candidate.document_identity,
                requested_action=requested_action,
                risk_tier=risk_tier,
                expected_effect=expected_effect,
                observation_generation=observation_generation,
                configuration_generation=configuration_generation,
                expires_at=expires_iso,
                expires_at_monotonic=expires_mono,
                candidate=candidate,
            )
            self._by_session.setdefault(session_id, {})[ref_id] = record
            return record

    def get_record(self, *, session_id: str, target_reference: str) -> SelectedTargetRecord:
        norm = (target_reference or "").strip().upper()
        with self._lock:
            sess_map = self._by_session.get(session_id, {})
            rec = sess_map.get(norm)
            if rec is None:
                for other_sess, other_map in self._by_session.items():
                    if other_sess != session_id and norm in other_map:
                        raise ScreenTargetingError(
                            "PERMISSION_DENIED",
                            f"Target reference '{norm}' belongs to a different session.",
                        )
                raise ScreenTargetingError(
                    "REFERENCE_EXPIRED",
                    f"Target reference '{norm}' not found in current session.",
                )
        if self._clock() > rec.expires_at_monotonic:
            raise ScreenTargetingError(
                "REFERENCE_EXPIRED",
                f"Target reference '{norm}' has expired.",
            )
        return rec

    def clear_session(self, session_id: str) -> int:
        with self._lock:
            return len(self._by_session.pop(session_id, {}))

    def clear_all(self) -> None:
        with self._lock:
            self._by_session.clear()
