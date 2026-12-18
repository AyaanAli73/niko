"""Public Windows UI Automation observation facade (Part 8.1)."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.errors import VisionObservationError
from jarvis_lite.vision.models import (
    CanonicalControlType,
    ObservationStatus,
    UIElementObservation,
    WindowObservation,
)
from jarvis_lite.vision.observation_store import SessionObservationStore
from jarvis_lite.vision.reference_registry import ElementReferenceRegistry
from jarvis_lite.vision.windows import (
    ForegroundTargetResolver,
    TraversalBudgets,
    WindowsUiaBackend,
    probe_uia_availability,
)


class WindowsUiaService:
    """Strictly read-only foreground window UIA observer with session-bound references."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        backend: WindowsUiaBackend | None = None,
        foreground_resolver: ForegroundTargetResolver | None = None,
    ) -> None:
        self._config = config
        self._backend = backend or WindowsUiaBackend()
        self._fg = foreground_resolver or ForegroundTargetResolver()
        u_cfg = config.screen.uia
        self._store = SessionObservationStore(
            max_observations_per_session=u_cfg.max_observations_per_session,
            max_cached_bytes=u_cfg.max_cached_observation_bytes,
        )
        self._refs = ElementReferenceRegistry(max_references_per_session=u_cfg.max_references_per_session)

    @property
    def store(self) -> SessionObservationStore:
        return self._store

    @property
    def references(self) -> ElementReferenceRegistry:
        return self._refs

    def observe_active_window(
        self,
        *,
        session_id: str = "default",
        request_id: str = "",
        max_depth: int | None = None,
        max_elements: int | None = None,
        tree_view: str | None = None,
        cancel_event: threading.Event | None = None,
        require_enabled: bool = True,
    ) -> WindowObservation:
        obs_id = f"obs_{uuid.uuid4().hex[:10]}"
        req_id = request_id or f"req_{uuid.uuid4().hex[:8]}"
        scr = self._config.screen
        u_cfg = scr.uia

        if require_enabled and (not scr.enabled or not u_cfg.enabled):
            return WindowObservation(
                observation_id=obs_id,
                request_id=req_id,
                session_id=session_id,
                source_backend="uia",
                status=ObservationStatus.OBSERVATION_DISABLED,
                error_code="OBSERVATION_DISABLED",
                error_message="Screen observation is disabled in configuration ([screen].enabled = false).",
            )
        if cancel_event is not None and cancel_event.is_set():
            return WindowObservation(
                observation_id=obs_id,
                request_id=req_id,
                session_id=session_id,
                source_backend="uia",
                status=ObservationStatus.CANCELLED,
                error_code="CANCELLED",
                error_message="Observation cancelled before foreground resolution.",
            )

        target = self._fg.resolve_active()
        if not target.found:
            return WindowObservation(
                observation_id=obs_id,
                request_id=req_id,
                session_id=session_id,
                source_backend="uia",
                status=ObservationStatus.NO_FOREGROUND_WINDOW,
                error_code="NO_FOREGROUND_WINDOW",
                error_message=target.reason,
            )
        if not target.allowed:
            return WindowObservation(
                observation_id=obs_id,
                request_id=req_id,
                session_id=session_id,
                source_backend="uia",
                status=ObservationStatus.PROTECTED_TARGET,
                target_hwnd=target.hwnd,
                target_pid=target.pid,
                window_class=target.window_class,
                error_code="PROTECTED_TARGET",
                error_message=target.reason,
            )

        eff_depth = min(int(max_depth or u_cfg.max_depth), 8)
        eff_elements = min(int(max_elements or u_cfg.max_elements), 300)
        eff_view = tree_view if tree_view in {"control", "content"} else u_cfg.tree_view
        budgets = TraversalBudgets(
            max_depth=max(1, eff_depth),
            max_elements=max(1, eff_elements),
            max_children_per_node=u_cfg.max_children_per_node,
            max_property_calls=u_cfg.max_property_calls,
            timeout_seconds=float(u_cfg.observation_timeout_seconds),
            max_response_bytes=u_cfg.max_response_bytes,
        )
        now_dt = datetime.now(timezone.utc)
        obs_at = now_dt.isoformat(timespec="seconds")
        exp_at = (now_dt + timedelta(seconds=int(u_cfg.observation_ttl_seconds))).isoformat(timespec="seconds")

        try:
            trav = self._backend.observe_hwnd(
                hwnd=target.hwnd,
                tree_view=eff_view,
                budgets=budgets,
                session_id=session_id,
                observation_id=obs_id,
                target_pid=target.pid,
                target_ctime=target.process_creation_time,
                expires_at=exp_at,
                cancel_event=cancel_event,
            )
        except VisionObservationError as exc:
            st = ObservationStatus(exc.code) if exc.code in ObservationStatus.__members__ else ObservationStatus.FAILED
            return WindowObservation(
                observation_id=obs_id,
                request_id=req_id,
                session_id=session_id,
                source_backend="uia",
                status=st,
                target_hwnd=target.hwnd,
                target_pid=target.pid,
                error_code=exc.code,
                error_message=exc.message,
            )

        # Verify foreground identity did not change mid-traversal
        if not self._fg.verify_unchanged(target):
            return WindowObservation(
                observation_id=obs_id,
                request_id=req_id,
                session_id=session_id,
                source_backend="uia",
                status=ObservationStatus.TARGET_CHANGED,
                target_hwnd=target.hwnd,
                target_pid=target.pid,
                error_code="TARGET_CHANGED",
                error_message="Foreground window changed during UIA traversal; observation invalidated.",
            )

        if trav.cancelled:
            return WindowObservation(
                observation_id=obs_id,
                request_id=req_id,
                session_id=session_id,
                source_backend="uia",
                status=ObservationStatus.CANCELLED,
                error_code="CANCELLED",
                error_message="Observation cancelled during traversal.",
            )
        if trav.timed_out and not trav.elements:
            return WindowObservation(
                observation_id=obs_id,
                request_id=req_id,
                session_id=session_id,
                source_backend="uia",
                status=ObservationStatus.TIMEOUT,
                error_code="TIMEOUT",
                error_message="Observation deadline reached before collecting elements.",
            )

        status = ObservationStatus.OBSERVED if trav.complete else ObservationStatus.PARTIALLY_OBSERVED
        root_ref = trav.elements[0].element_reference if trav.elements else None
        obs = WindowObservation(
            observation_id=obs_id,
            request_id=req_id,
            session_id=session_id,
            source_backend="uia",
            status=status,
            target_hwnd=target.hwnd,
            target_pid=target.pid,
            target_process_creation_time=target.process_creation_time,
            application_id=target.application_id,
            window_class=target.window_class,
            safe_window_title=target.title[:160],
            target_identity_fingerprint=target.identity_fingerprint,
            window_bounds=target.bounds,
            monitor_id=target.monitor_id,
            observed_at=obs_at,
            expires_at=exp_at,
            coordinate_space="physical_screen_pixels",
            root_element_reference=root_ref,
            elements=trav.elements,
            visited_element_count=trav.visited_count,
            retained_element_count=trav.retained_count,
            redacted_element_count=trav.redacted_count,
            property_call_count=trav.property_call_count,
            maximum_observed_depth=trav.max_observed_depth,
            complete=trav.complete,
            truncation_reasons=trav.truncation_reasons,
        )
        self._store.put(obs)
        self._refs.register_observation(obs)
        return obs

    def list_controls(
        self,
        *,
        session_id: str = "default",
        control_type: str | None = None,
        visible_only: bool = False,
    ) -> tuple[WindowObservation | None, list[UIElementObservation]]:
        obs = self._store.get_latest(session_id)
        if obs is None:
            return None, []
        items = list(obs.elements)
        if control_type:
            ct_up = control_type.strip().upper()
            if ct_up in CanonicalControlType.__members__:
                items = [e for e in items if e.control_type.value == ct_up]
        if visible_only:
            items = [e for e in items if e.state.offscreen is False and e.state.bounds_valid]
        return obs, items

    def inspect_control(
        self,
        *,
        session_id: str = "default",
        element_reference: str,
        revalidate_foreground: bool = True,
    ) -> tuple[bool, ObservationStatus, UIElementObservation | None, str]:
        fg_hwnd = fg_pid = fg_bounds = None
        if revalidate_foreground:
            cur = self._fg.resolve_active()
            if not cur.found:
                return False, ObservationStatus.NO_FOREGROUND_WINDOW, None, "No active foreground window."
            fg_hwnd = cur.hwnd
            fg_pid = cur.pid
            if cur.bounds is not None:
                fg_bounds = (cur.bounds.left, cur.bounds.top, cur.bounds.right, cur.bounds.bottom)
        return self._refs.resolve(
            session_id=session_id,
            element_reference=element_reference,
            current_foreground_hwnd=fg_hwnd,
            current_foreground_pid=fg_pid,
            current_foreground_bounds=fg_bounds,
        )

    def clear_context(self, *, session_id: str | None = None) -> dict[str, int]:
        if session_id:
            return {
                "observations_cleared": self._store.clear_session(session_id),
                "references_cleared": self._refs.clear_session(session_id),
            }
        return {
            "observations_cleared": self._store.clear_all(),
            "references_cleared": self._refs.clear_all(),
        }

    def get_status(self) -> dict[str, Any]:
        uia_ok, uia_note = probe_uia_availability()
        return {
            "enabled": self._config.screen.enabled,
            "backend": self._config.screen.backend,
            "observation_only": self._config.screen.observation_only,
            "uia_available": uia_ok,
            "uia_note": uia_note,
            "store": self._store.stats(),
            "references": self._refs.stats(),
        }

    def shutdown(self) -> None:
        self._store.clear_all()
        self._refs.clear_all()
        self._backend.shutdown()
