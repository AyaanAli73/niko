"""Target identity, protected-window, and argument validation for window operations."""

from __future__ import annotations

import os
from collections.abc import Callable

import psutil

from jarvis_lite.tools.window_management.errors import WindowValidationError
from jarvis_lite.tools.window_management.models import (
    TargetIdentitySnapshot,
    WindowBounds,
    WindowInfo,
)
from jarvis_lite.tools.windows_native.window_api import win32_window_api

PROTECTED_WINDOW_CLASSES = frozenset(
    {
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "Progman",
        "WorkerW",
        "DV2ControlHost",
        "ForegroundStaging",
        "LockScreenController",
        "Credential Dialog Xaml Host",
    }
)
PROTECTED_PROCESS_NAMES = frozenset(
    {
        "logonui.exe",
        "consent.exe",
        "csrss.exe",
        "winlogon.exe",
        "lsass.exe",
    }
)


def is_protected_window(class_name: str, process_name: str | None = None) -> bool:
    """Return True if the window belongs to protected OS/shell/UAC infrastructure."""
    if class_name in PROTECTED_WINDOW_CLASSES:
        return True
    if process_name and process_name.lower() in PROTECTED_PROCESS_NAMES:
        return True
    return False


def validate_window_eligible(
    win: WindowInfo,
    *,
    allow_protected: bool = False,
    require_verified_identity: bool = True,
) -> None:
    """Ensure a discovered WindowInfo is eligible for state-changing actions."""
    if not allow_protected and (not win.manageable or is_protected_window(win.window_class)):
        raise WindowValidationError(
            f"Target window '{win.window_class}' is a protected or non-manageable system surface.",
            "TARGET_RESTRICTED",
        )
    if win.process_id == os.getpid():
        raise WindowValidationError(
            "Cannot perform desktop window mutations on JARVIS Lite's own process.",
            "TARGET_RESTRICTED",
        )
    if require_verified_identity and win.identity_verification_status == "unverified":
        raise WindowValidationError(
            "Window application identity could not be verified.",
            "IDENTITY_UNVERIFIED",
        )


def revalidate_target_identity(
    snapshot: TargetIdentitySnapshot,
    *,
    is_window_fn: Callable[[int], bool] = win32_window_api.is_window,
    get_pid_fn: Callable[[int], int | None] = win32_window_api.get_window_pid,
    get_proc_create_fn: Callable[[int], float | None] | None = None,
) -> None:
    """Revalidate HWND existence, owning PID, and process creation time immediately before action."""
    if not is_window_fn(snapshot.native_handle):
        raise WindowValidationError(
            "Target window no longer exists.",
            "TARGET_STALE",
        )

    current_pid = get_pid_fn(snapshot.native_handle)
    if current_pid is None or current_pid != snapshot.process_id:
        raise WindowValidationError(
            "Target window handle was reassigned or owning process changed.",
            "TARGET_STALE",
        )

    if snapshot.process_creation_time is not None:
        if get_proc_create_fn is not None:
            actual_ct = get_proc_create_fn(current_pid)
        else:
            try:
                actual_ct = float(psutil.Process(current_pid).create_time())
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                raise WindowValidationError(
                    "Owning process is no longer accessible.",
                    "TARGET_STALE",
                )
        if actual_ct is None or abs(actual_ct - snapshot.process_creation_time) > 1.0:
            raise WindowValidationError(
                "Owning process identity changed (possible PID reuse).",
                "TARGET_STALE",
            )


def validate_move_coordinates(x: int, y: int) -> tuple[int, int]:
    if not isinstance(x, int) or isinstance(x, bool) or not isinstance(y, int) or isinstance(y, bool):
        raise WindowValidationError("Coordinates must be integers.", "INVALID_ARGUMENT")
    if not (-32768 <= x <= 32768) or not (-32768 <= y <= 32768):
        raise WindowValidationError(
            f"Coordinates ({x}, {y}) are outside valid Win32 range.",
            "INVALID_ARGUMENT",
        )
    return x, y


def validate_resize_dimensions(width: int, height: int) -> tuple[int, int]:
    if (
        not isinstance(width, int)
        or isinstance(width, bool)
        or not isinstance(height, int)
        or isinstance(height, bool)
    ):
        raise WindowValidationError("Dimensions must be integers.", "INVALID_ARGUMENT")
    if width < 100 or height < 80 or width > 16384 or height > 16384:
        raise WindowValidationError(
            f"Requested size {width}x{height} is outside allowed bounds (100x80 .. 16384x16384).",
            "INVALID_ARGUMENT",
        )
    return width, height


def ensure_bounds_visible_on_work_area(
    bounds: WindowBounds, work_area: WindowBounds
) -> WindowBounds:
    """Adjust bounds if completely off-screen so at least the title area remains accessible."""
    w = bounds.width
    h = bounds.height
    left = max(work_area.left - max(0, w - 120), min(bounds.left, work_area.right - 120))
    top = max(work_area.top, min(bounds.top, work_area.bottom - 80))
    return WindowBounds(left=left, top=top, right=left + w, bottom=top + h)
