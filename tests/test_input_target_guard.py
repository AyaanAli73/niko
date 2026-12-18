"""Unit tests for InputTargetGuard: terminals, protected windows, foreground & point-under-cursor."""

from __future__ import annotations

import os
from dataclasses import dataclass

import pytest

from jarvis_lite.tools.input_control.errors import InputTargetError
from jarvis_lite.tools.input_control.target_guard import InputTargetGuard
from jarvis_lite.tools.window_management.models import WindowBounds, WindowInfo, WindowState
from jarvis_lite.tools.window_management.resolver import WindowResolution
from jarvis_lite.tools.windows_native.window_api import NativeWindowRecord


@dataclass
class _StubResolver:
    resolution: WindowResolution

    def resolve(self, target: str, *, operation=None) -> WindowResolution:
        return self.resolution


def _make_win(
    *,
    hwnd: int = 101,
    pid: int = 2001,
    app_id: str = "notepad",
    window_class: str = "Notepad",
    state: WindowState = WindowState.NORMAL,
    foreground: bool = True,
) -> WindowInfo:
    return WindowInfo(
        window_id="W1",
        native_handle=hwnd,
        process_id=pid,
        process_creation_time=1234.0,
        app_id=app_id,
        app_display_name="Notepad",
        title="Untitled - Notepad",
        window_class=window_class,
        state=state,
        visible=True,
        foreground=foreground,
        minimized=(state == WindowState.MINIMIZED),
        maximized=False,
        cloaked=False,
        bounds=WindowBounds(left=100, top=100, right=900, bottom=700),
        monitor_id="M1",
    )


def _native_rec(hwnd: int, pid: int, cls: str) -> NativeWindowRecord:
    return NativeWindowRecord(
        hwnd=hwnd,
        pid=pid,
        title="Mock",
        class_name=cls,
        visible=True,
        minimized=False,
        maximized=False,
        cloaked=False,
        rect=(100, 100, 900, 700),
        owner_hwnd=0,
        is_tool_window=False,
        is_resizable=True,
        is_maximizable=True,
    )


def test_blocks_terminal_process_and_window_class() -> None:
    term_win = _make_win(hwnd=303, pid=999, app_id="pwsh", window_class="CASCADIA_HOSTING_WINDOW_CLASS")
    guard = InputTargetGuard(
        window_resolver=_StubResolver(WindowResolution(resolved=True, window=term_win)),  # type: ignore[arg-type]
        foreground_hwnd_fn=lambda: 303,
        proc_name_fn=lambda pid: "windowsterminal.exe",
        revalidate_fn=lambda snap: None,
    )
    with pytest.raises(InputTargetError) as exc:
        guard.validate_named_target("terminal")
    assert exc.value.error_code == "TERMINAL_TARGET_RESTRICTED"


def test_requires_foreground_and_detects_focus_change_between_batches() -> None:
    win = _make_win(hwnd=101, pid=2001)
    fg = [202]
    guard = InputTargetGuard(
        window_resolver=_StubResolver(WindowResolution(resolved=True, window=win)),  # type: ignore[arg-type]
        foreground_hwnd_fn=lambda: fg[0],
        proc_name_fn=lambda pid: "notepad.exe",
        revalidate_fn=lambda snap: None,
    )
    with pytest.raises(InputTargetError) as exc:
        guard.validate_named_target("notepad", require_foreground=True)
    assert exc.value.error_code == "TARGET_NOT_FOREGROUND"

    fg[0] = 101
    assert guard.validate_named_target("notepad", require_foreground=True).native_handle == 101

    # Simulate user switching focus mid-typing
    fg[0] = 555
    with pytest.raises(InputTargetError) as exc_ch:
        guard.verify_still_foreground(win)
    assert exc_ch.value.error_code == "TARGET_CHANGED"


def test_validate_point_target_blocks_protected_jarvis_self_and_covered_windows() -> None:
    win = _make_win(hwnd=101, pid=2001)
    guard_jarvis = InputTargetGuard(
        window_resolver=_StubResolver(WindowResolution(resolved=True, window=win)),  # type: ignore[arg-type]
        root_hwnd_at_point_fn=lambda x, y: 777,
        inspect_hwnd_fn=lambda h: _native_rec(h, os.getpid(), "TkTopLevel"),
        proc_name_fn=lambda pid: "python.exe",
    )
    with pytest.raises(InputTargetError) as exc_self:
        guard_jarvis.validate_point_target(300, 300)
    assert exc_self.value.error_code == "TARGET_RESTRICTED"

    guard_covered = InputTargetGuard(
        window_resolver=_StubResolver(WindowResolution(resolved=True, window=win)),  # type: ignore[arg-type]
        root_hwnd_at_point_fn=lambda x, y: 888,
        inspect_hwnd_fn=lambda h: _native_rec(h, 4000, "Chrome_WidgetWin_1"),
        proc_name_fn=lambda pid: "chrome.exe",
    )
    with pytest.raises(InputTargetError) as exc_cov:
        guard_covered.validate_point_target(300, 300, expected_win=win)
    assert exc_cov.value.error_code == "TARGET_COVERED"
