"""Unit tests for JARVIS-owned input state tracking and LIFO cleanup."""

from __future__ import annotations

from jarvis_lite.tools.input_control.input_state import InputStateTracker
from jarvis_lite.tools.input_control.models import CleanupStatus, MouseButton
from jarvis_lite.tools.windows_native.input_api import SendInputOutcome


def test_cleanup_not_needed_when_nothing_owned() -> None:
    tracker = InputStateTracker(active_operation_id="op1")
    called = []

    status = tracker.cleanup(
        send_vk_fn=lambda ev: (called.append(ev), SendInputOutcome(len(ev), len(ev), True))[1],
        send_mouse_fn=lambda *a, **kw: SendInputOutcome(1, 1, True),
    )
    assert status == CleanupStatus.NOT_NEEDED
    assert called == []


def test_cleanup_releases_only_owned_keys_and_buttons_lifo() -> None:
    tracker = InputStateTracker(active_operation_id="op2")
    tracker.record_key_down(0x11, False)  # Ctrl
    tracker.record_key_down(0x10, False)  # Shift
    tracker.record_mouse_down(MouseButton.LEFT)

    released_vks: list[tuple[int, bool, bool]] = []
    released_buttons: list[tuple[int, int]] = []

    def fake_vk(ev):
        released_vks.extend(ev)
        return SendInputOutcome(len(ev), len(ev), True)

    def fake_mouse(down_flag, up_flag, *, down=True, up=True):
        released_buttons.append((up_flag, 1 if up and not down else 0))
        return SendInputOutcome(1, 1, True)

    status = tracker.cleanup(send_vk_fn=fake_vk, send_mouse_fn=fake_mouse)
    assert status == CleanupStatus.COMPLETE
    assert released_vks == [(0x10, True, False), (0x11, True, False)]
    assert len(released_buttons) == 1
    assert tracker.pressed_owned_keys == []
    assert tracker.pressed_owned_mouse_buttons == []


def test_cleanup_failure_marks_cleanup_blocked() -> None:
    tracker = InputStateTracker(active_operation_id="op3")
    tracker.record_key_down(0x11, False)

    status = tracker.cleanup(
        send_vk_fn=lambda ev: SendInputOutcome(len(ev), 0, False),
        send_mouse_fn=lambda *a, **kw: SendInputOutcome(1, 1, True),
    )
    assert status == CleanupStatus.CLEANUP_FAILED
    assert tracker.cleanup_blocked is True
