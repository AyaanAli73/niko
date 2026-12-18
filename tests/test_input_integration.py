"""Integration tests for InputExecutor, MouseToolService, KeyboardToolService, health, and lock serialization."""

from __future__ import annotations

import threading

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.input_control.emergency_stop import EmergencyStopController
from jarvis_lite.tools.input_control.executor import InputExecutor
from jarvis_lite.tools.input_control.input_state import InputStateTracker
from jarvis_lite.tools.input_control.keyboard import KeyboardController
from jarvis_lite.tools.input_control.models import (
    CleanupStatus,
    InputActionRequest,
    InputActionStatus,
    InputOperation,
)
from jarvis_lite.tools.input_control.mouse import MouseController
from jarvis_lite.tools.keyboard_tools import KeyboardToolService
from jarvis_lite.tools.mouse_tools import MouseToolService
from jarvis_lite.tools.window_management.models import MonitorInfo, WindowBounds


class _MonitorsStub:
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


class _GuardStub:
    def validate_named_target(self, target: str, **kw):
        return None

    def verify_still_foreground(self, win) -> None:
        return None

    def validate_point_target(self, x: int, y: int, *, expected_win=None) -> int:
        return 123


def test_executor_non_blocking_lock_rejects_concurrent_input_and_cleans_up_finally() -> None:
    estop = EmergencyStopController(enabled=False, corner_failsafe_enabled=False)
    entered = threading.Event()
    release = threading.Event()

    class _SlowMouse(MouseController):
        def execute(self, request: InputActionRequest, state: InputStateTracker, **kw):
            entered.set()
            release.wait(timeout=2.0)
            return super().execute(request, state, **kw)

    cursor_pos = [200, 200]

    def _get_cur() -> tuple[int, int]:
        return (cursor_pos[0], cursor_pos[1])

    def _set_cur(x: int, y: int) -> bool:
        cursor_pos[0], cursor_pos[1] = x, y
        return True

    ex = InputExecutor(
        mouse_controller=_SlowMouse(
            monitors=_MonitorsStub(),  # type: ignore[arg-type]
            target_guard=_GuardStub(),  # type: ignore[arg-type]
            emergency_stop=estop,
            get_cursor_fn=_get_cur,
            set_cursor_fn=_set_cur,
        ),
        keyboard_controller=KeyboardController(
            monitors=_MonitorsStub(),  # type: ignore[arg-type]
            target_guard=_GuardStub(),  # type: ignore[arg-type]
            emergency_stop=estop,
        ),
        emergency_stop=estop,
    )

    first_res = []
    t = threading.Thread(
        target=lambda: first_res.append(
            ex.execute(
                InputActionRequest(operation=InputOperation.MOUSE_MOVE, arguments={"x": 400, "y": 400}, duration_seconds=0.01),
                arm_emergency_hotkey=False,
            )
        )
    )
    t.start()
    assert entered.wait(timeout=1.5)

    second = ex.execute(InputActionRequest(operation=InputOperation.MOUSE_POSITION), arm_emergency_hotkey=False)
    assert second.status == InputActionStatus.FAILED
    assert second.error_code == "INPUT_LOCK_BUSY"

    release.set()
    t.join(timeout=2.0)
    assert first_res and first_res[0].status == InputActionStatus.SUCCESS_VERIFIED
    assert first_res[0].cleanup_status == CleanupStatus.NOT_NEEDED


def test_facades_share_executor_and_honor_disabled_config() -> None:
    cfg_mgr = ConfigurationManager()
    cfg = cfg_mgr.load().config
    mouse = MouseToolService(config=cfg)
    kbd = KeyboardToolService(config=cfg, executor=mouse.executor)
    assert mouse.executor is kbd.executor

    pos = mouse.position()
    assert pos.status == InputActionStatus.SUCCESS_VERIFIED

    mv = mouse.move(500, 300, dry_run=True)
    assert mv.status == InputActionStatus.DRY_RUN_COMPLETED

    disabled = mouse.executor.execute(
        InputActionRequest(operation=InputOperation.MOUSE_MOVE, arguments={"x": 500, "y": 300}),
        keyboard_mouse_enabled=False,
    )
    assert disabled.status == InputActionStatus.DISABLED
    assert disabled.error_code == "INPUT_CONTROL_DISABLED"


def test_health_check_reports_keyboard_mouse_implemented_and_future_part24() -> None:
    report = run_health_check()
    comps = {c.identifier: c for c in report.components}
    assert "keyboard_mouse" in comps
    assert comps["keyboard_mouse"].implemented is True
    assert comps["keyboard_mouse"].status == "HEALTHY"
    assert comps["system_controls"].implemented is True
    assert comps["browser_automation"].implemented is True
    assert comps["search_tools"].implemented is True
    assert comps["browser_reliability"].implemented is True
    assert comps["file_workflows"].implemented is True
    assert comps["file_workflows"].status == "HEALTHY"
