"""Unit tests for EmergencyStopController, hotkey registration errors, and corner failsafe."""

from __future__ import annotations

import threading

from jarvis_lite.tools.input_control.emergency_stop import EmergencyStopController
from jarvis_lite.tools.window_management.models import MonitorInfo, WindowBounds


class _FakeListener:
    def __init__(self, *, hotkey_spec: str, on_triggered, ok: bool = True) -> None:
        self.hotkey_spec = hotkey_spec
        self.on_triggered = on_triggered
        self.ok = ok
        self.started = False
        self.stopped = False
        self.error: str | None = None if ok else "Hotkey busy"

    def start(self) -> bool:
        self.started = True
        return self.ok

    def stop(self) -> None:
        self.stopped = True


def _mon() -> list[MonitorInfo]:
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


def test_emergency_stop_arm_trigger_and_disarm() -> None:
    holder: list[_FakeListener] = []

    def factory(**kw):
        inst = _FakeListener(**kw, ok=True)
        holder.append(inst)
        return inst

    ctrl = EmergencyStopController(hotkey_spec="ctrl+alt+f12", listener_factory=factory)
    token = threading.Event()
    ok, err = ctrl.arm(token)
    assert ok is True
    assert err is None
    assert len(holder) == 1 and holder[0].started

    assert ctrl.trigger_stop() is True
    assert token.is_set()
    assert ctrl.triggered_at_monotonic is not None

    ctrl.disarm()
    assert holder[0].stopped
    assert ctrl.trigger_stop() is False


def test_corner_failsafe_sets_token_when_cursor_hits_top_left() -> None:
    ctrl = EmergencyStopController(
        enabled=False,
        corner_failsafe_enabled=True,
        cursor_pos_fn=lambda: (1, 2),
    )
    token = threading.Event()
    assert ctrl.check_corner_failsafe(_mon(), token) is True
    assert token.is_set()


def test_hotkey_registration_failure_is_non_fatal() -> None:
    ctrl = EmergencyStopController(
        hotkey_spec="ctrl+alt+f12",
        listener_factory=lambda **kw: _FakeListener(**kw, ok=False),
    )
    token = threading.Event()
    ok, err = ctrl.arm(token)
    assert ok is False
    assert err is not None
