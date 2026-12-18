"""Mocked unit tests for BrightnessController & DisplayToolService (Section 72)."""

from __future__ import annotations

import threading

from jarvis_lite.tools.display import DisplayToolService
from jarvis_lite.tools.system_control.brightness_controller import BrightnessController
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlRequest,
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.windows_native.display_backend import RawDisplayBrightness


class _MockDisplayBackend:
    def __init__(self, displays: list[RawDisplayBrightness], *, readback_val: int | None = None) -> None:
        self.displays = displays
        self.readback_val = readback_val
        self.writes: list[tuple[str, int]] = []

    def list_displays(self, *, preferred_backend: str = "auto") -> list[RawDisplayBrightness]:
        return list(self.displays)

    def get_brightness(self, display_id: str, *, preferred_backend: str = "auto") -> RawDisplayBrightness:
        for d in self.displays:
            if d.display_id == display_id:
                return d
        raise RuntimeError("DISPLAY_NOT_FOUND")

    def set_brightness(
        self, display_id: str, percent: int, *, preferred_backend: str = "auto"
    ) -> RawDisplayBrightness:
        self.writes.append((display_id, percent))
        new_pct = self.readback_val if self.readback_val is not None else percent
        for i, d in enumerate(self.displays):
            if d.display_id == display_id:
                updated = RawDisplayBrightness(
                    display_id=d.display_id,
                    display_name=d.display_name,
                    backend=d.backend,
                    supported=d.supported,
                    current_percent=new_pct,
                    min_value=d.min_value,
                    max_value=d.max_value,
                    supported_levels=d.supported_levels,
                )
                self.displays[i] = updated
                return updated
        raise RuntimeError("DISPLAY_NOT_FOUND")


def _panel(did: str = "D1", cur: int = 50, levels=(0, 10, 25, 50, 75, 100), supported: bool = True) -> RawDisplayBrightness:
    return RawDisplayBrightness(
        display_id=did,
        display_name=f"Panel {did}",
        backend="WINDOWS_WMI" if supported else "UNSUPPORTED",
        supported=supported,
        current_percent=cur if supported else None,
        min_value=0 if supported else None,
        max_value=100 if supported else None,
        supported_levels=levels if supported else None,
    )


def test_brightness_get_set_discrete_levels_and_minimum_guard() -> None:
    bk = _MockDisplayBackend([_panel("D1", cur=50, levels=(0, 10, 25, 45, 75, 100))])
    svc = DisplayToolService(backend=bk)

    r_get = svc.get_brightness()
    assert r_get.status == SystemControlStatus.SUCCESS_VERIFIED
    assert r_get.observed_value_after == 50

    # 40 snaps to discrete hardware level 45 (difference > 2 triggers warning, readback reports 45)
    r_set = svc.set_brightness(40)
    assert r_set.observed_value_after == 45
    assert bk.writes[-1] == ("D1", 45)

    # Below minimum visibility guard (10%) rejected without write
    r_min = svc.set_brightness(5)
    assert r_min.status == SystemControlStatus.INVALID_ARGUMENT
    assert r_min.error_code == "BRIGHTNESS_SAFETY_LIMIT"


def test_unsupported_monitor_multi_monitor_ambiguity_dry_run_and_cancel() -> None:
    svc_unsup = DisplayToolService(backend=_MockDisplayBackend([_panel("D1", supported=False)]))
    assert svc_unsup.set_brightness(50).status == SystemControlStatus.UNSUPPORTED_OPERATION

    bk_multi = _MockDisplayBackend([_panel("D1"), _panel("D2")])
    svc_multi = DisplayToolService(backend=bk_multi)
    assert svc_multi.set_brightness(60).status == SystemControlStatus.INVALID_ARGUMENT
    assert svc_multi.set_brightness(60, target_display="D2").status == SystemControlStatus.ADJUSTED_VALUE_VERIFIED or svc_multi.set_brightness(75, target_display="D2").status == SystemControlStatus.SUCCESS_VERIFIED

    dry = svc_multi.set_brightness(75, target_display="D1", dry_run=True)
    assert dry.status == SystemControlStatus.DRY_RUN_COMPLETED

    tok = threading.Event()
    tok.set()
    ctrl = BrightnessController(bk_multi)
    canc = ctrl.execute(
        SystemControlRequest(operation=SystemControlOperation.DISPLAY_GET_BRIGHTNESS, cancellation_token=tok)
    )
    assert canc.status == SystemControlStatus.CANCELLED
    assert canc.verification_level == SystemVerificationLevel.NOT_EXECUTED
