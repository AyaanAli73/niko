"""Foreground window resolution & identity verification reusing Phase 02 WindowDiscoveryService."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.window_management.discovery import WindowDiscoveryService
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.privacy_policy import classify_window_privacy
from jarvis_lite.vision.windows.bounds_validator import validate_physical_bounds


@dataclass(frozen=True)
class ResolvedForegroundTarget:
    found: bool
    allowed: bool
    hwnd: int = 0
    pid: int = 0
    process_name: str = ""
    process_creation_time: str = ""
    application_id: str = ""
    window_class: str = ""
    title: str = ""
    window_state: str = "UNKNOWN"
    bounds: PhysicalBounds | None = None
    monitor_id: str = ""
    identity_fingerprint: str = ""
    reason: str = ""


class ForegroundTargetResolver:
    """Authoritative foreground window resolver backed by Phase 02 Win32 discovery."""

    def __init__(self, discovery: WindowDiscoveryService | None = None) -> None:
        self._discovery = discovery or WindowDiscoveryService(
            app_registry=ApplicationRegistry(),
            monitor_service=MonitorDiscoveryService(),
        )

    def resolve_active(self) -> ResolvedForegroundTarget:
        win = self._discovery.get_foreground_window()
        if win is None or getattr(win, "hwnd", 0) <= 0:
            return ResolvedForegroundTarget(found=False, allowed=False, reason="No eligible foreground window found.")

        pid = int(getattr(win, "process_id", 0) or 0)
        proc_name = str(getattr(win, "process_name", "") or "")
        proc_ctime = str(getattr(win, "process_creation_time", "") or "")
        win_cls = str(getattr(win, "class_name", "") or "")
        title = str(getattr(win, "title", "") or "")
        app_id = str(getattr(win, "app_id", "") or "")
        monitor_id = str(getattr(win, "monitor_id", "") or "")
        w_state = str(getattr(getattr(win, "state", None), "value", "UNKNOWN"))
        raw_b = getattr(win, "bounds", None)
        bounds = validate_physical_bounds(raw_b) if raw_b is not None else None

        if pid <= 0:
            return ResolvedForegroundTarget(
                found=True,
                allowed=False,
                hwnd=int(win.hwnd),
                window_class=win_cls,
                title=title,
                reason="Owning process identity could not be established.",
            )

        allowed, rej_reason = classify_window_privacy(
            window_class=win_cls,
            process_name=proc_name,
            window_title=title,
        )
        fp_blob = json.dumps(
            {
                "hwnd": int(win.hwnd),
                "pid": pid,
                "ctime": proc_ctime,
                "cls": win_cls,
            },
            sort_keys=True,
        ).encode("utf-8")
        fp = hashlib.sha256(fp_blob).hexdigest()[:16]

        return ResolvedForegroundTarget(
            found=True,
            allowed=allowed,
            hwnd=int(win.hwnd),
            pid=pid,
            process_name=proc_name,
            process_creation_time=proc_ctime,
            application_id=app_id,
            window_class=win_cls,
            title=title,
            window_state=w_state,
            bounds=bounds,
            monitor_id=monitor_id,
            identity_fingerprint=fp,
            reason=rej_reason if not allowed else "Foreground window identity verified.",
        )

    def verify_unchanged(self, target: ResolvedForegroundTarget) -> bool:
        cur = self.resolve_active()
        return (
            cur.found
            and cur.allowed
            and cur.hwnd == target.hwnd
            and cur.pid == target.pid
            and cur.identity_fingerprint == target.identity_fingerprint
        )
