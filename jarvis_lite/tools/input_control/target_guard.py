"""Target window, terminal-surface, foreground, and point-under-cursor guards."""

from __future__ import annotations

import os
from collections.abc import Callable

import psutil

from jarvis_lite.tools.input_control.errors import InputTargetError
from jarvis_lite.tools.window_management.errors import WindowValidationError
from jarvis_lite.tools.window_management.models import WindowInfo, WindowOperation
from jarvis_lite.tools.window_management.resolver import WindowTargetResolver
from jarvis_lite.tools.window_management.validation import (
    is_protected_window,
    revalidate_target_identity,
    validate_window_eligible,
)
from jarvis_lite.tools.windows_native.input_api import win32_input_api
from jarvis_lite.tools.windows_native.window_api import win32_window_api

TERMINAL_PROCESS_NAMES = frozenset(
    {
        "cmd.exe",
        "powershell.exe",
        "pwsh.exe",
        "windowsterminal.exe",
        "wt.exe",
        "conhost.exe",
        "mintty.exe",
        "bash.exe",
    }
)
TERMINAL_WINDOW_CLASSES = frozenset({"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"})


def _get_proc_name(pid: int) -> str | None:
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return None


class InputTargetGuard:
    """Enforces verified-target, non-terminal, non-protected, and foreground rules."""

    def __init__(
        self,
        *,
        window_resolver: WindowTargetResolver,
        foreground_hwnd_fn: Callable[[], int | None] = win32_window_api.get_foreground_hwnd,
        root_hwnd_at_point_fn: Callable[[int, int], int | None] = win32_input_api.get_root_hwnd_at_point,
        inspect_hwnd_fn: Callable = win32_window_api.inspect_hwnd,
        proc_name_fn: Callable[[int], str | None] = _get_proc_name,
        revalidate_fn: Callable = revalidate_target_identity,
    ) -> None:
        self._resolver = window_resolver
        self._get_fg = foreground_hwnd_fn
        self._root_at_pt = root_hwnd_at_point_fn
        self._inspect = inspect_hwnd_fn
        self._proc_name = proc_name_fn
        self._revalidate = revalidate_fn

    def validate_named_target(
        self,
        target: str,
        *,
        require_foreground: bool = True,
        allow_protected: bool = False,
        allow_terminal: bool = False,
        require_verified_identity: bool = True,
    ) -> WindowInfo:
        """Resolve and validate an eligible non-terminal target window."""
        res = self._resolver.resolve(target, operation=WindowOperation.FOCUS)
        if not res.resolved or res.window is None:
            code = (
                "TARGET_AMBIGUOUS"
                if res.error_code == "TARGET_AMBIGUOUS"
                else "TARGET_NOT_FOUND"
            )
            raise InputTargetError(res.message, code)

        win = res.window
        try:
            validate_window_eligible(
                win,
                allow_protected=allow_protected,
                require_verified_identity=require_verified_identity,
            )
            self._revalidate(win.to_identity_snapshot())
        except WindowValidationError as exc:
            code = "TARGET_RESTRICTED" if exc.error_code == "TARGET_RESTRICTED" else "TARGET_CHANGED"
            raise InputTargetError(str(exc), code) from exc

        pname = self._proc_name(win.process_id)
        if not allow_terminal and (
            (pname and pname.lower() in TERMINAL_PROCESS_NAMES)
            or win.window_class in TERMINAL_WINDOW_CLASSES
        ):
            raise InputTargetError(
                "Keyboard or text injection into terminal/shell applications is prohibited.",
                "TERMINAL_TARGET_RESTRICTED",
            )

        if require_foreground:
            fg_hwnd = self._get_fg()
            if fg_hwnd != win.native_handle:
                raise InputTargetError(
                    f"Target window '{win.app_display_name}' is not currently in the foreground. Focus it first.",
                    "TARGET_NOT_FOREGROUND",
                )

        return win

    def verify_still_foreground(self, win: WindowInfo) -> None:
        """Re-check foreground and HWND identity between typing batches or clicks."""
        try:
            self._revalidate(win.to_identity_snapshot())
        except WindowValidationError as exc:
            raise InputTargetError(str(exc), "TARGET_CHANGED") from exc
        if self._get_fg() != win.native_handle:
            raise InputTargetError(
                "Active foreground window changed during input operation; stopping safely.",
                "TARGET_CHANGED",
            )

    def validate_point_target(
        self,
        x: int,
        y: int,
        *,
        expected_win: WindowInfo | None = None,
        allow_protected: bool = False,
    ) -> int:
        """Inspect WindowFromPoint to ensure (x, y) is not covered or protected."""
        hwnd = self._root_at_pt(x, y)
        if not hwnd:
            raise InputTargetError(
                f"No accessible window found under coordinates ({x}, {y}).",
                "TARGET_NOT_FOUND",
            )
        rec = self._inspect(hwnd)
        if rec is None:
            raise InputTargetError(
                f"Window under ({x}, {y}) is inaccessible or closed.",
                "TARGET_NOT_FOUND",
            )
        pname = self._proc_name(rec.pid)
        if not allow_protected and (is_protected_window(rec.class_name, pname) or rec.pid == os.getpid()):
            raise InputTargetError(
                f"Point ({x}, {y}) targets a protected or JARVIS-owned window.",
                "TARGET_RESTRICTED",
            )
        if expected_win is not None and hwnd != expected_win.native_handle:
            raise InputTargetError(
                f"Point ({x}, {y}) is covered by a different window than '{expected_win.app_display_name}'.",
                "TARGET_COVERED",
            )
        return hwnd
