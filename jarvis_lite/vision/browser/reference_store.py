"""Session-bound browser element references (B001..) with dynamic DOM & navigation freshness."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.vision.browser.models import (
    BrowserElementObservation,
    BrowserObservation,
)
from jarvis_lite.vision.models import ObservationStatus


def _is_expired(expires_at: str) -> bool:
    if not expires_at:
        return True
    try:
        dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        return datetime.now(timezone.utc) >= dt
    except ValueError:
        return True


class BrowserReferenceStore:
    """Stores bounded BrowserObservation snapshots and session-bound B001.. references."""

    def __init__(self, *, max_observations_per_session: int = 3) -> None:
        self._max_obs = max(1, int(max_observations_per_session))
        self._lock = threading.RLock()
        self._obs_by_session: dict[str, list[BrowserObservation]] = {}
        self._refs_by_session: dict[str, dict[str, tuple[BrowserObservation, BrowserElementObservation]]] = {}

    def register_observation(self, obs: BrowserObservation) -> None:
        if obs.status not in {ObservationStatus.OBSERVED, ObservationStatus.PARTIALLY_OBSERVED}:
            return
        with self._lock:
            bucket = self._obs_by_session.setdefault(obs.session_id, [])
            while len(bucket) >= self._max_obs:
                bucket.pop(0)
            bucket.append(obs)
            ref_map: dict[str, tuple[BrowserObservation, BrowserElementObservation]] = {}
            for el in obs.elements:
                if el.reference_eligible and el.element_reference:
                    ref_map[el.element_reference] = (obs, el)
            self._refs_by_session[obs.session_id] = ref_map

    def get_latest(self, session_id: str) -> BrowserObservation | None:
        with self._lock:
            lst = self._obs_by_session.get(session_id)
            if not lst:
                return None
            latest = lst[-1]
            if _is_expired(latest.expires_at):
                return None
            return latest

    def resolve(
        self,
        *,
        session_id: str,
        element_reference: str,
        current_browser_session_id: str | None = None,
        current_page_id: str | None = None,
        current_navigation_generation: int | None = None,
        current_document_identity: str | None = None,
        live_match_count: int | None = None,
        live_dom_node_token: str | None = None,
    ) -> tuple[bool, ObservationStatus, BrowserElementObservation | None, str]:
        with self._lock:
            ref_map = self._refs_by_session.get(session_id)
            if not ref_map or element_reference not in ref_map:
                return False, ObservationStatus.ELEMENT_NOT_AVAILABLE, None, f"Reference '{element_reference}' not found in session."
            obs, el = ref_map[element_reference]
            if _is_expired(obs.expires_at):
                return False, ObservationStatus.REFERENCE_EXPIRED, None, "Browser observation reference has expired."
            if current_browser_session_id is not None and current_browser_session_id != obs.managed_browser_session_id:
                return False, ObservationStatus.TARGET_CHANGED, None, "Managed browser session changed."
            if current_page_id is not None and current_page_id != obs.page_id:
                return False, ObservationStatus.TARGET_CHANGED, None, "Active browser tab/page changed."
            if current_navigation_generation is not None and current_navigation_generation != obs.navigation_generation:
                return False, ObservationStatus.TARGET_CHANGED, None, "Page navigated since observation."
            if current_document_identity is not None and current_document_identity != obs.document_identity:
                return False, ObservationStatus.TARGET_CHANGED, None, "Document identity changed since observation."
            if live_match_count is not None:
                if live_match_count == 0:
                    return False, ObservationStatus.ELEMENT_NOT_AVAILABLE, None, "Element no longer present in live DOM."
                if live_match_count > 1 or el.locator_descriptor.ambiguous:
                    return False, ObservationStatus.REFERENCE_AMBIGUOUS, None, f"Element reference '{element_reference}' is ambiguous ({live_match_count} matches)."
            if (
                live_match_count == 1
                and el.identity_evidence is not None
                and el.identity_evidence.dom_node_token
                and live_dom_node_token != el.identity_evidence.dom_node_token
            ):
                return False, ObservationStatus.TARGET_CHANGED, None, "DOM node was dynamically replaced; refresh observation required."
            return True, ObservationStatus.OBSERVED, el, "Browser element reference valid for read-only inspection."

    def clear_session(self, session_id: str) -> dict[str, int]:
        with self._lock:
            o_cnt = len(self._obs_by_session.pop(session_id, []))
            r_cnt = len(self._refs_by_session.pop(session_id, {}))
            return {"observations_cleared": o_cnt, "references_cleared": r_cnt}

    def clear_all(self) -> dict[str, int]:
        with self._lock:
            o_cnt = sum(len(v) for v in self._obs_by_session.values())
            r_cnt = sum(len(v) for v in self._refs_by_session.values())
            self._obs_by_session.clear()
            self._refs_by_session.clear()
            return {"observations_cleared": o_cnt, "references_cleared": r_cnt}

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "sessions": len(self._obs_by_session),
                "observations": sum(len(v) for v in self._obs_by_session.values()),
                "active_references": sum(len(v) for v in self._refs_by_session.values()),
            }
