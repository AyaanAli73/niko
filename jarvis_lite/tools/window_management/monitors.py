"""On-demand multi-monitor discovery service."""

from __future__ import annotations

from collections.abc import Callable

from jarvis_lite.tools.window_management.models import MonitorInfo, WindowBounds
from jarvis_lite.tools.windows_native.monitor_api import (
    NativeMonitorRecord,
    win32_monitor_api,
)


class MonitorDiscoveryService:
    """Enumerates connected monitors and work areas on demand."""

    def __init__(
        self,
        *,
        monitor_enum_fn: Callable[[], list[NativeMonitorRecord]] | None = None,
        monitor_for_hwnd_fn: Callable[[int], int | None] | None = None,
    ) -> None:
        self._enum_monitors = monitor_enum_fn or win32_monitor_api.enum_monitors
        self._mon_for_hwnd = monitor_for_hwnd_fn or win32_monitor_api.monitor_handle_for_window

    def list_monitors(self) -> list[MonitorInfo]:
        raw = self._enum_monitors()
        # Sort primary monitor first, then left-to-right, top-to-bottom
        ordered = sorted(
            raw,
            key=lambda m: (0 if m.is_primary else 1, m.monitor_rect[0], m.monitor_rect[1]),
        )
        monitors: list[MonitorInfo] = []
        for idx, m in enumerate(ordered, start=1):
            monitors.append(
                MonitorInfo(
                    monitor_id=f"M{idx}",
                    index=idx,
                    hmonitor=m.hmonitor,
                    is_primary=m.is_primary,
                    bounds=WindowBounds(*m.monitor_rect),
                    work_area=WindowBounds(*m.work_rect),
                    dpi_x=m.dpi_x,
                    dpi_y=m.dpi_y,
                )
            )
        return monitors

    def find_monitor_for_hwnd(self, hwnd: int, monitors: list[MonitorInfo] | None = None) -> MonitorInfo | None:
        mons = monitors if monitors is not None else self.list_monitors()
        if not mons:
            return None
        hmon = self._mon_for_hwnd(hwnd)
        if hmon is not None:
            for m in mons:
                if m.hmonitor == hmon:
                    return m
        return next((m for m in mons if m.is_primary), mons[0])

    def resolve_monitor(self, selector: str | int) -> MonitorInfo | None:
        mons = self.list_monitors()
        if not mons:
            return None
        if isinstance(selector, int):
            return next((m for m in mons if m.index == selector), None)
        cleaned = str(selector).strip().lower()
        if cleaned in {"primary", "main", "1"}:
            return next((m for m in mons if m.is_primary), mons[0])
        if cleaned.startswith("m") and cleaned[1:].isdigit():
            idx = int(cleaned[1:])
            return next((m for m in mons if m.index == idx), None)
        if cleaned.isdigit():
            idx = int(cleaned)
            return next((m for m in mons if m.index == idx), None)
        return None
