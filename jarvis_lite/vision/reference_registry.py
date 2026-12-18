"""Session-bound element reference resolution with strict staleness & identity checks."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.vision.models import (
    ObservationStatus,
    UIElementObservation,
    WindowObservation,
)


def _is_expired(expires_at: str) -> bool:
    if not expires_at:
        return True
    try:
        dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        return datetime.now(timezone.utc) >= dt
    except ValueError:
        return True


class ElementReferenceRegistry:
    """Maps session-bound opaque references (E001..) to observation elements and validates freshness."""

    def __init__(self, *, max_references_per_session: int = 300) -> None:
        self._max_refs = max(10, int(max_references_per_session))
        self._lock = threading.RLock()
        self._refs: dict[str, dict[str, tuple[WindowObservation, UIElementObservation]]] = {}

    def register_observation(self, obs: WindowObservation) -> None:
        if obs.status not in {ObservationStatus.OBSERVED, ObservationStatus.PARTIALLY_OBSERVED}:
            return
        with self._lock:
            session_map: dict[str, tuple[WindowObservation, UIElementObservation]] = {}
            for el in obs.elements:
                if not el.reference_eligible or not el.element_reference:
                    continue
                if len(session_map) >= self._max_refs:
                    break
                session_map[el.element_reference] = (obs, el)
            self._refs[obs.session_id] = session_map

    def resolve(
        self,
        *,
        session_id: str,
        element_reference: str,
        current_foreground_hwnd: int | None = None,
        current_foreground_pid: int | None = None,
        current_foreground_bounds: tuple[int, int, int, int] | None = None,
    ) -> tuple[bool, ObservationStatus, UIElementObservation | None, str]:
        with self._lock:
            session_map = self._refs.get(session_id)
            if not session_map or element_reference not in session_map:
                return (
                    False,
                    ObservationStatus.ELEMENT_NOT_AVAILABLE,
                    None,
                    f"Element reference '{element_reference}' not found in session '{session_id}'.",
                )
            obs, el = session_map[element_reference]
            if _is_expired(obs.expires_at):
                return False, ObservationStatus.REFERENCE_EXPIRED, None, "Observation reference has expired."
            if current_foreground_hwnd is not None and current_foreground_hwnd != obs.target_hwnd:
                return False, ObservationStatus.TARGET_CHANGED, None, "Foreground HWND changed since observation."
            if current_foreground_pid is not None and current_foreground_pid != obs.target_pid:
                return False, ObservationStatus.TARGET_CHANGED, None, "Foreground process ID changed since observation."
            if current_foreground_bounds is not None and obs.window_bounds is not None:
                old_b = (obs.window_bounds.left, obs.window_bounds.top, obs.window_bounds.right, obs.window_bounds.bottom)
                if current_foreground_bounds != old_b:
                    return False, ObservationStatus.TARGET_CHANGED, None, "Target window moved or resized; refresh observation required."
            return True, ObservationStatus.OBSERVED, el, "Reference valid for read-only inspection."

    def clear_session(self, session_id: str) -> int:
        with self._lock:
            old = self._refs.pop(session_id, {})
            return len(old)

    def clear_all(self) -> int:
        with self._lock:
            cnt = sum(len(v) for v in self._refs.values())
            self._refs.clear()
            return cnt

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "sessions": len(self._refs),
                "active_references": sum(len(v) for v in self._refs.values()),
            }
