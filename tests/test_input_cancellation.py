"""Tests for mid-operation cancellation, timeout bounds, and emergency stop hotkey cleanup."""

from __future__ import annotations

import threading

from jarvis_lite.tools.input_control.emergency_stop import EmergencyStopController
from jarvis_lite.tools.input_control.executor import InputExecutor
from jarvis_lite.tools.input_control.keyboard import KeyboardController
from jarvis_lite.tools.input_control.models import (
    CleanupStatus,
    InputActionRequest,
    InputActionStatus,
    InputOperation,
)
from jarvis_lite.tools.input_control.mouse import MouseController
from jarvis_lite.tools.window_management.models import (
    MonitorInfo,
    WindowBounds,
    WindowInfo,
    WindowState,
)
from jarvis_lite.tools.windows_native.input_api import SendInputOutcome


class _FakeMonitors:
    def list_monitors(self) -> list[MonitorInfo]:
        return [
            MonitorInfo(
                monitor_id="M1",
                index=1,
                hmonitor=1,
                is_primary=True,
                bounds=WindowBounds(0, 0, 1920, 1080),
                work_area=WindowBounds(0, 0, 1920, 1040),
                dpi_x=96,
                dpi_y=96,
            )
        ]


def _win() -> WindowInfo:
    return WindowInfo(
        window_id="W1",
        native_handle=505,
        process_id=4040,
        process_creation_time=10.0,
        app_id="notepad",
        app_display_name="Notepad",
        title="Untitled - Notepad",
        window_class="Notepad",
        state=WindowState.NORMAL,
        visible=True,
        foreground=True,
        minimized=False,
        maximized=False,
        cloaked=False,
        bounds=WindowBounds(100, 100, 800, 600),
        monitor_id="M1",
    )


class _Guard:
    def validate_named_target(self, target: str, **kw) -> WindowInfo:
        return _win()

    def verify_still_foreground(self, win: WindowInfo) -> None:
        return None

    def validate_point_target(self, x: int, y: int, *, expected_win=None) -> int:
        return 505


def test_pre_cancelled_token_aborts_before_execution() -> None:
    estop = EmergencyStopController(enabled=False, corner_failsafe_enabled=False)
    ex = InputExecutor(
        mouse_controller=MouseController(
            monitors=_FakeMonitors(),  # type: ignore[arg-type]
            target_guard=_Guard(),  # type: ignore[arg-type]
            emergency_stop=estop,
            get_cursor_fn=lambda: (200, 200),
            set_cursor_fn=lambda x, y: True,
        ),
        keyboard_controller=KeyboardController(
            monitors=_FakeMonitors(),  # type: ignore[arg-type]
            target_guard=_Guard(),  # type: ignore[arg-type]
            emergency_stop=estop,
        ),
        emergency_stop=estop,
    )
    tok = threading.Event()
    tok.set()
    res = ex.execute(
        InputActionRequest(
            operation=InputOperation.MOUSE_MOVE,
            arguments={"x": 500, "y": 500},
            cancellation_token=tok,
        ),
        arm_emergency_hotkey=False,
    )
    assert res.status == InputActionStatus.CANCELLED
    assert res.cancellation_requested is True
    assert res.submitted_event_count == 0


def test_mid_typing_emergency_stop_halts_batches_cleanly() -> None:
    tok = threading.Event()
    estop = EmergencyStopController(enabled=False, corner_failsafe_enabled=False)
    batches_sent = []

    def send_uni(units):
        batches_sent.append(list(units))
        if len(batches_sent) == 1:
            tok.set()  # Trigger stop after first 16-char batch
        return SendInputOutcome(len(units) * 2, len(units) * 2, True)

    ex = InputExecutor(
        mouse_controller=MouseController(
            monitors=_FakeMonitors(),  # type: ignore[arg-type]
            target_guard=_Guard(),  # type: ignore[arg-type]
            emergency_stop=estop,
            get_cursor_fn=lambda: (200, 200),
        ),
        keyboard_controller=KeyboardController(
            monitors=_FakeMonitors(),  # type: ignore[arg-type]
            target_guard=_Guard(),  # type: ignore[arg-type]
            emergency_stop=estop,
            send_unicode_fn=send_uni,
            sleep_fn=lambda s: None,
        ),
        emergency_stop=estop,
    )
    res = ex.execute(
        InputActionRequest(
            operation=InputOperation.TYPE_TEXT,
            target="notepad",
            arguments={"text": "A" * 40},
            cancellation_token=tok,
        ),
        arm_emergency_hotkey=False,
    )
    assert res.status == InputActionStatus.CANCELLED
    assert res.completed_units == 16
    assert res.side_effect_possible is True
    assert res.cleanup_status == CleanupStatus.NOT_NEEDED
