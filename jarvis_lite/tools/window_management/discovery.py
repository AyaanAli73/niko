"""On-demand desktop window discovery with application association and temporary IDs."""

from __future__ import annotations

import os
import time
from collections.abc import Callable

import psutil

from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.window_management.models import (
    WindowBounds,
    WindowInfo,
    WindowState,
)
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.window_management.validation import is_protected_window
from jarvis_lite.tools.windows_native.window_api import (
    NativeWindowRecord,
    win32_window_api,
)


def _default_proc_info(pid: int) -> tuple[str | None, float | None]:
    try:
        p = psutil.Process(pid)
        return p.name(), float(p.create_time())
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return None, None


def _classify_state(rec: NativeWindowRecord) -> WindowState:
    if rec.cloaked:
        return WindowState.CLOAKED
    if not rec.visible:
        return WindowState.HIDDEN
    if rec.minimized:
        return WindowState.MINIMIZED
    if rec.maximized:
        return WindowState.MAXIMIZED
    return WindowState.NORMAL


class WindowDiscoveryService:
    """Enumerates top-level windows on demand and binds temporary session IDs (W1, W2...)."""

    def __init__(
        self,
        *,
        app_registry: ApplicationRegistry,
        monitor_service: MonitorDiscoveryService | None = None,
        enum_windows_fn: Callable[[], list[NativeWindowRecord]] | None = None,
        foreground_hwnd_fn: Callable[[], int | None] | None = None,
        proc_info_fn: Callable[[int], tuple[str | None, float | None]] = _default_proc_info,
        selection_ttl_seconds: float = 45.0,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._app_registry = app_registry
        self._monitors = monitor_service or MonitorDiscoveryService()
        self._enum_windows = enum_windows_fn or win32_window_api.enum_top_level_windows
        self._get_foreground = foreground_hwnd_fn or win32_window_api.get_foreground_hwnd
        self._proc_info = proc_info_fn
        self._selection_ttl = max(5.0, selection_ttl_seconds)
        self._clock = clock_fn

        # Session-local temporary selection map: "W1" -> WindowInfo
        self._last_snapshot: dict[str, WindowInfo] = {}
        self._last_snapshot_time: float = 0.0

        # Build reverse lookup: expected_process_name_lower -> (app_id, display_name)
        self._proc_to_app: dict[str, tuple[str, str]] = {}
        for defn in self._app_registry.list_applications():
            for pname in defn.expected_process_names:
                self._proc_to_app.setdefault(pname.lower(), (defn.app_id, defn.display_name))

    def enumerate_windows(
        self,
        *,
        app_id: str | None = None,
        include_hidden: bool = False,
        only_minimized: bool = False,
        only_maximized: bool = False,
    ) -> list[WindowInfo]:
        """Enumerate relevant desktop windows on demand and assign temporary W1..Wn IDs."""
        raw_records = self._enum_windows()
        fg_hwnd = self._get_foreground()
        monitors = self._monitors.list_monitors()
        now_mono = self._clock()
        self_pid = os.getpid()

        proc_cache: dict[int, tuple[str | None, float | None]] = {}
        windows: list[WindowInfo] = []
        counter = 1

        for rec in raw_records:
            if not include_hidden and not rec.visible:
                continue
            if rec.cloaked and not include_hidden:
                continue
            if rec.is_tool_window and rec.owner_hwnd != 0:
                continue
            width = rec.rect[2] - rec.rect[0]
            height = rec.rect[3] - rec.rect[1]
            if not rec.minimized and (width <= 0 or height <= 0):
                continue

            if rec.pid not in proc_cache:
                proc_cache[rec.pid] = self._proc_info(rec.pid)
            proc_name, create_time = proc_cache[rec.pid]

            protected = is_protected_window(rec.class_name, proc_name) or (rec.pid == self_pid)

            matched_app_id: str | None = None
            display_name = proc_name or "Unknown Application"
            id_status = "unverified"
            if proc_name and proc_name.lower() in self._proc_to_app:
                matched_app_id, display_name = self._proc_to_app[proc_name.lower()]
                id_status = "verified"

            if app_id and matched_app_id != app_id:
                continue

            state = _classify_state(rec)
            if only_minimized and state != WindowState.MINIMIZED:
                continue
            if only_maximized and state != WindowState.MAXIMIZED:
                continue

            mon = self._monitors.find_monitor_for_hwnd(rec.hwnd, monitors)
            wid = f"W{counter}"
            counter += 1

            win_info = WindowInfo(
                window_id=wid,
                native_handle=rec.hwnd,
                process_id=rec.pid,
                process_creation_time=create_time,
                app_id=matched_app_id,
                app_display_name=display_name,
                title=rec.title,
                window_class=rec.class_name,
                state=state,
                visible=rec.visible,
                foreground=(fg_hwnd is not None and rec.hwnd == fg_hwnd),
                minimized=rec.minimized,
                maximized=rec.maximized,
                cloaked=rec.cloaked,
                bounds=WindowBounds(*rec.rect),
                monitor_id=mon.monitor_id if mon else None,
                owner_window_id=rec.owner_hwnd,
                is_resizable=rec.is_resizable,
                is_maximizable=rec.is_maximizable,
                manageable=not protected,
                identity_verification_status=id_status,
                observed_monotonic=now_mono,
            )
            windows.append(win_info)

        # Store temporary selection snapshot only when enumerating full unfiltered list or app-filtered
        self._last_snapshot = {w.window_id.upper(): w for w in windows}
        self._last_snapshot_time = now_mono
        return windows

    def find_by_application(self, app_id: str) -> list[WindowInfo]:
        return self.enumerate_windows(app_id=app_id)

    def get_foreground_window(self) -> WindowInfo | None:
        fg_hwnd = self._get_foreground()
        if not fg_hwnd:
            return None
        for w in self.enumerate_windows(include_hidden=True):
            if w.native_handle == fg_hwnd:
                return w
        return None

    def get_by_selection_id(self, selection_id: str) -> tuple[WindowInfo | None, str | None]:
        """Look up a temporary selection ID (e.g. 'W1'); returns (WindowInfo, error_code)."""
        key = selection_id.strip().upper()
        if not self._last_snapshot or key not in self._last_snapshot:
            return None, "SELECTION_NOT_FOUND"
        if (self._clock() - self._last_snapshot_time) > self._selection_ttl:
            return None, "SELECTION_EXPIRED"
        return self._last_snapshot[key], None
