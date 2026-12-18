"""Mocked unit tests for KeyboardController: keys, shortcuts, Hindi/English typing, foreground recheck."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.input_control.emergency_stop import EmergencyStopController
from jarvis_lite.tools.input_control.errors import InputTargetError, InputValidationError
from jarvis_lite.tools.input_control.input_state import InputStateTracker
from jarvis_lite.tools.input_control.keyboard import KeyboardController
from jarvis_lite.tools.input_control.models import (
    InputActionRequest,
    InputActionStatus,
    InputOperation,
)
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


class _GuardStub:
    def __init__(self, drop_fg_after_batches: int | None = None) -> None:
        self.drop_after = drop_fg_after_batches
        self.rechecks = 0

    def validate_named_target(self, target: str, **kw) -> WindowInfo:
        return _win()

    def verify_still_foreground(self, win: WindowInfo) -> None:
        self.rechecks += 1
        if self.drop_after is not None and self.rechecks >= self.drop_after:
            raise InputTargetError("Foreground focus changed!", "TARGET_CHANGED")


def _make_kbd(*, phys_held_vk: int | None = None, drop_fg_after: int | None = None):
    vk_log: list[tuple[int, bool, bool]] = []
    uni_log: list[list[int]] = []

    ctrl = KeyboardController(
        monitors=_FakeMonitors(),  # type: ignore[arg-type]
        target_guard=_GuardStub(drop_fg_after_batches=drop_fg_after),  # type: ignore[arg-type]
        emergency_stop=EmergencyStopController(enabled=False, corner_failsafe_enabled=False),
        send_vk_fn=lambda ev: (vk_log.extend(ev), SendInputOutcome(len(ev), len(ev), True))[1],
        send_unicode_fn=lambda units: (uni_log.append(list(units)), SendInputOutcome(len(units) * 2, len(units) * 2, True))[1],
        is_phys_pressed_fn=lambda vk: (vk == phys_held_vk),
        sleep_fn=lambda s: None,
    )
    return ctrl, vk_log, uni_log


def test_key_press_repeat_and_missing_target_rejected() -> None:
    ctrl, vk_log, _ = _make_kbd()
    state = InputStateTracker()

    with pytest.raises(InputValidationError) as exc_miss:
        ctrl.execute(InputActionRequest(operation=InputOperation.KEY_PRESS, arguments={"key": "enter"}), state)
    assert exc_miss.value.error_code == "MISSING_TARGET"

    res = ctrl.execute(
        InputActionRequest(operation=InputOperation.KEY_REPEAT, target="notepad", arguments={"key": "tab", "count": 3}),
        state,
    )
    assert res.status == InputActionStatus.INPUT_SUBMITTED
    assert res.completed_units == 3
    assert len(vk_log) == 6  # 3 * (down + up)


def test_shortcut_detects_physical_modifier_conflict() -> None:
    ctrl, vk_log, _ = _make_kbd(phys_held_vk=0x10)  # Shift held physically while requesting Ctrl+C
    state = InputStateTracker()
    with pytest.raises(InputValidationError) as exc:
        ctrl.execute(
            InputActionRequest(operation=InputOperation.KEY_SHORTCUT, target="notepad", arguments={"shortcut": "ctrl+c"}),
            state,
        )
    assert exc.value.error_code == "MODIFIER_CONFLICT"
    assert vk_log == []


def test_unicode_typing_english_hindi_privacy_filtered_and_foreground_recheck() -> None:
    ctrl, _, uni_log = _make_kbd()
    state = InputStateTracker()

    text = "Hello, नमस्ते!"
    res = ctrl.execute(
        InputActionRequest(operation=InputOperation.TYPE_TEXT, target="notepad", arguments={"text": text}),
        state,
    )
    assert res.status == InputActionStatus.INPUT_SUBMITTED
    assert res.completed_units == len(text)
    assert "नमस्ते" not in res.safe_message
    assert "Hello" not in res.safe_message
    assert "text" not in res.to_dict()
    assert len(uni_log) == 1

    # Multi-batch (40 chars -> 3 batches of 16,16,8) drops foreground on batch 2
    ctrl_drop, _, _ = _make_kbd(drop_fg_after=1)
    with pytest.raises(InputTargetError) as exc_fg:
        ctrl_drop.execute(
            InputActionRequest(operation=InputOperation.TYPE_TEXT, target="notepad", arguments={"text": "A" * 40}),
            state,
        )
    assert exc_fg.value.error_code == "TARGET_CHANGED"
