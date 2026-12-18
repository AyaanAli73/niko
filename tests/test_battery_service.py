"""Mocked unit tests for BatteryService & AC/battery diagnostics (Section 73)."""

from __future__ import annotations

import json
from types import SimpleNamespace

from jarvis_lite.tools.system_control.battery_service import BatteryService
from jarvis_lite.tools.system_control.models import (
    PowerSourceType,
    SystemControlOperation,
    SystemControlRequest,
    SystemControlStatus,
)
from jarvis_lite.tools.windows_native.power_api import WindowsSystemPowerRaw


def test_desktop_without_battery_never_reports_zero_percent() -> None:
    svc = BatteryService(
        psutil_battery_fn=lambda: None,
        win_power_fn=lambda: WindowsSystemPowerRaw(
            ac_line_status=1,
            battery_flag=128,
            battery_life_percent=255,
            system_status_flag=0,
            battery_life_time_sec=0xFFFFFFFF,
        ),
    )
    res = svc.execute(SystemControlRequest(operation=SystemControlOperation.BATTERY_STATUS))
    assert res.status == SystemControlStatus.SUCCESS_VERIFIED
    assert res.details["battery_present"] is False
    assert res.details["percentage"] is None
    assert res.details["power_source"] == PowerSourceType.AC_POWER.value
    json.dumps(res.to_dict())


def test_laptop_battery_charging_and_unlimited_runtime_sentinel() -> None:
    svc = BatteryService(
        psutil_battery_fn=lambda: SimpleNamespace(percent=67, secsleft=-2, power_plugged=True),
        win_power_fn=lambda: WindowsSystemPowerRaw(
            ac_line_status=1,
            battery_flag=9,  # 8 (charging) | 1 (high)
            battery_life_percent=67,
            system_status_flag=0,
            battery_life_time_sec=0xFFFFFFFF,
        ),
    )
    st = svc.inspect()
    assert st.battery_present is True
    assert st.percentage == 67
    assert st.power_source == PowerSourceType.AC_POWER
    assert st.charging_state == "charging"
    assert st.estimate_available is False
    assert st.estimated_seconds_remaining is None


def test_ac_plugged_not_actively_charging_and_psutil_exception_handling() -> None:
    def _boom():
        raise RuntimeError("sensor read failed")

    svc = BatteryService(
        psutil_battery_fn=_boom,
        win_power_fn=lambda: WindowsSystemPowerRaw(
            ac_line_status=1,
            battery_flag=1,  # NOT charging bit 0x08
            battery_life_percent=100,
            system_status_flag=0,
            battery_life_time_sec=0xFFFFFFFF,
        ),
    )
    st = svc.inspect()
    assert st.battery_present is True
    assert st.percentage == 100
    assert st.charging_state == "not_charging"
