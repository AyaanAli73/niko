"""Mocked unit tests for MouseController bounded moves, clicks, scrolling, and drag."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.input_control.emergency_stop import EmergencyStopController
from jarvis_lite.tools.input_control.errors import InputTargetError, InputValidationError
from jarvis_lite.tools.input_control.input_state import InputStateTracker
from jarvis_lite.tools.input_control.models import (
    InputActionRequest,
    InputActionStatus,
    InputOperation,
    MouseButton,
)
from jarvis_lite.tools.input_control.mouse import MouseController
from jarvis_lite.tools.window_management.models import MonitorInfo, WindowBounds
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


class _SafeGuard:
    def __init__(self, start_hwnd: int = 100, end_hwnd: int = 100) -> None:
        self.start_hwnd = start_hwnd
        self.end_hwnd = end_hwnd
        self.calls = 0

    def validate_named_target(self, target: str, *, require_foreground: bool = False):
        return None

    def validate_point_target(self, x: int, y: int, *, expected_win=None) -> int:
        self.calls += 1
        return self.start_hwnd if self.calls == 1 else self.end_hwnd


def _make_mouse(*, start_hwnd: int = 100, end_hwnd: int = 100):
    cursor = [200, 200]
    button_events: list[tuple[bool, bool]] = []
    wheel_events: list[tuple[int, bool]] = []

    def set_cur(x: int, y: int) -> bool:
        cursor[0], cursor[1] = x, y
        return True

    def send_btn(down_f, up_f, *, down=True, up=True) -> SendInputOutcome:
        button_events.append((down, up))
        return SendInputOutcome(1, 1, True)

    def send_wheel(delta: int, *, horizontal: bool = False) -> SendInputOutcome:
        wheel_events.append((delta, horizontal))
        return SendInputOutcome(1, 1, True)

    ctrl = MouseController(
        monitors=_FakeMonitors(),  # type: ignore[arg-type]
        target_guard=_SafeGuard(start_hwnd, end_hwnd),  # type: ignore[arg-type]
        emergency_stop=EmergencyStopController(enabled=False, corner_failsafe_enabled=False),
        get_cursor_fn=lambda: (cursor[0], cursor[1]),
        set_cursor_fn=set_cur,
        send_button_fn=send_btn,
        send_wheel_fn=send_wheel,
        sleep_fn=lambda s: None,
    )
    return ctrl, cursor, button_events, wheel_events


def test_mouse_position_and_dry_run_move_do_not_mutate_cursor() -> None:
    ctrl, cursor, _, _ = _make_mouse()
    state = InputStateTracker()

    pos_res = ctrl.execute(InputActionRequest(operation=InputOperation.MOUSE_POSITION), state)
    assert pos_res.status == InputActionStatus.SUCCESS_VERIFIED
    assert pos_res.observed_coordinates == {"x": 200, "y": 200}

    dry_res = ctrl.execute(
        InputActionRequest(operation=InputOperation.MOUSE_MOVE, arguments={"x": 600, "y": 400}, dry_run=True),
        state,
    )
    assert dry_res.status == InputActionStatus.DRY_RUN_COMPLETED
    assert cursor == [200, 200]


def test_mouse_move_relative_and_click_limits() -> None:
    ctrl, cursor, btn_ev, _ = _make_mouse()
    state = InputStateTracker()

    mv = ctrl.execute(
        InputActionRequest(operation=InputOperation.MOUSE_MOVE_RELATIVE, arguments={"dx": 50, "dy": -30}, duration_seconds=0.05),
        state,
    )
    assert mv.status == InputActionStatus.SUCCESS_VERIFIED
    assert cursor == [250, 170]

    click_res = ctrl.execute(
        InputActionRequest(operation=InputOperation.MOUSE_CLICK, arguments={"button": MouseButton.RIGHT, "x": 400, "y": 400, "count": 2}),
        state,
        max_click_count=5,
    )
    assert click_res.status == InputActionStatus.INPUT_SUBMITTED
    assert click_res.completed_units == 2
    assert len(btn_ev) == 4  # 2 down + 2 up

    with pytest.raises(InputValidationError) as exc_cnt:
        ctrl.execute(
            InputActionRequest(operation=InputOperation.MOUSE_CLICK, arguments={"count": 9}),
            state,
            max_click_count=5,
        )
    assert exc_cnt.value.error_code == "INVALID_CLICK_COUNT"


def test_mouse_scroll_and_cross_window_drag_restriction() -> None:
    ctrl, cursor, btn_ev, wheel_ev = _make_mouse(start_hwnd=100, end_hwnd=100)
    state = InputStateTracker()

    scr = ctrl.execute(
        InputActionRequest(operation=InputOperation.MOUSE_SCROLL, arguments={"direction": "up", "steps": 3}),
        state,
    )
    assert scr.completed_units == 3
    assert all(d == 120 and not h for d, h in wheel_ev)

    drag = ctrl.execute(
        InputActionRequest(operation=InputOperation.MOUSE_DRAG, arguments={"start_x": 300, "start_y": 300, "end_x": 450, "end_y": 350}),
        state,
        allow_cross_window_drag=False,
    )
    assert drag.status == InputActionStatus.INPUT_SUBMITTED
    assert cursor == [450, 350]
    assert len(btn_ev) == 2  # down + up

    ctrl_cross, _, _, _ = _make_mouse(start_hwnd=100, end_hwnd=999)
    with pytest.raises(InputTargetError) as exc_cross:
        ctrl_cross.execute(
            InputActionRequest(operation=InputOperation.MOUSE_DRAG, arguments={"start_x": 300, "start_y": 300, "end_x": 450, "end_y": 350}),
            state,
            allow_cross_window_drag=False,
        )
    assert exc_cross.value.error_code == "CROSS_WINDOW_DRAG_FORBIDDEN"
