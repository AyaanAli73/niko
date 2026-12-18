"""Minimal read-only Win32 window observation via centralized window_api."""

from __future__ import annotations

from jarvis_lite.tools.application_registry.models import WindowObservation
from jarvis_lite.tools.windows_native.window_api import win32_window_api


def find_visible_windows_for_pids(target_pids: set[int]) -> list[WindowObservation]:
    """Enumerate visible top-level windows belonging to target_pids (read-only)."""
    if not target_pids or not win32_window_api.is_available():
        return []
    observations: list[WindowObservation] = []
    for rec in win32_window_api.enum_top_level_windows():
        if rec.visible and not rec.cloaked and rec.pid in target_pids:
            observations.append(
                WindowObservation(hwnd=rec.hwnd, pid=rec.pid, is_visible=True)
            )
    return observations
