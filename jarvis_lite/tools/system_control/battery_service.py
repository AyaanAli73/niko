"""Read-only battery and power-source diagnostics service using psutil & Win32."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import psutil

from jarvis_lite.tools.system_control.models import (
    BatteryStatus,
    PowerSourceType,
    SystemControlOperation,
    SystemControlRequest,
    SystemControlResult,
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.windows_native.power_api import (
    WindowsSystemPowerRaw,
    read_windows_system_power_status,
)

POWER_TIME_UNKNOWN = -1
POWER_TIME_UNLIMITED = -2
DWORD_UNKNOWN = 0xFFFFFFFF


class BatteryService:
    """Read-only battery and AC/battery power-source inspector."""

    def __init__(
        self,
        *,
        psutil_battery_fn: Callable[[], Any] = psutil.sensors_battery,
        win_power_fn: Callable[[], WindowsSystemPowerRaw | None] = read_windows_system_power_status,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._psutil_battery = psutil_battery_fn
        self._win_power = win_power_fn
        self._clock = clock_fn

    def inspect(self) -> BatteryStatus:
        try:
            ps = self._psutil_battery()
        except Exception:  # noqa: BLE001
            ps = None

        try:
            win_raw = self._win_power()
        except Exception:  # noqa: BLE001
            win_raw = None

        no_win_battery = win_raw is not None and (win_raw.battery_flag & 128) == 128
        if ps is None and (win_raw is None or no_win_battery or win_raw.battery_life_percent == 255):
            ac_source = (
                PowerSourceType.AC_POWER
                if (win_raw is not None and win_raw.ac_line_status == 1)
                else PowerSourceType.UNKNOWN
            )
            return BatteryStatus(
                battery_present=False,
                percentage=None,
                power_plugged=True if ac_source == PowerSourceType.AC_POWER else None,
                power_source=ac_source,
                charging_state="no_battery",
                battery_saver_active=(bool(win_raw.system_status_flag == 1) if win_raw else None),
                estimated_seconds_remaining=None,
                estimate_available=False,
            )

        pct: int | None = None
        if ps is not None and getattr(ps, "percent", None) is not None:
            pct = int(round(float(ps.percent)))
        elif win_raw is not None and 0 <= win_raw.battery_life_percent <= 100:
            pct = int(win_raw.battery_life_percent)

        plugged: bool | None = getattr(ps, "power_plugged", None) if ps is not None else None
        if plugged is None and win_raw is not None and win_raw.ac_line_status in (0, 1):
            plugged = win_raw.ac_line_status == 1

        if plugged is True:
            source = PowerSourceType.AC_POWER
        elif plugged is False:
            source = PowerSourceType.BATTERY_POWER
        else:
            source = PowerSourceType.UNKNOWN

        # Only report active "charging" when OS reports BatteryFlag bit 0x08 (not merely AC plugged at 100%)
        if win_raw is not None and win_raw.battery_flag != 255:
            if (win_raw.battery_flag & 8) == 8:
                charging_state = "charging"
            elif plugged is True:
                charging_state = "not_charging"
            else:
                charging_state = "discharging"
        else:
            charging_state = "unknown"

        secs = getattr(ps, "secsleft", None) if ps is not None else None
        est_sec: int | None = None
        est_avail = False
        if isinstance(secs, int) and secs >= 0 and secs != DWORD_UNKNOWN:
            est_sec = secs
            est_avail = True
        elif win_raw is not None and 0 <= win_raw.battery_life_time_sec < DWORD_UNKNOWN:
            est_sec = win_raw.battery_life_time_sec
            est_avail = True

        return BatteryStatus(
            battery_present=True,
            percentage=pct,
            power_plugged=plugged,
            power_source=source,
            charging_state=charging_state,
            battery_saver_active=(bool(win_raw.system_status_flag == 1) if win_raw else None),
            estimated_seconds_remaining=est_sec,
            estimate_available=est_avail,
        )

    def execute(
        self,
        request: SystemControlRequest,
        *,
        battery_enabled: bool = True,
    ) -> SystemControlResult:
        t0 = self._clock()

        def _ms() -> float:
            return round((self._clock() - t0) * 1000.0, 2)

        if not battery_enabled and request.operation == SystemControlOperation.BATTERY_STATUS:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=None,
                status=SystemControlStatus.FEATURE_DISABLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="FEATURE_DISABLED",
                safe_message="Battery inspection is disabled in configuration.",
            )

        st = self.inspect()
        if not st.battery_present:
            msg = "Sir, is system par battery information available nahi hai."
            if request.operation == SystemControlOperation.POWER_STATUS and st.power_source == PowerSourceType.AC_POWER:
                msg = "Sir, system AC power par hai (battery present nahi hai)."
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="system_battery",
                status=SystemControlStatus.SUCCESS_VERIFIED,
                verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                observed_value_after=st.to_dict(),
                duration_ms=_ms(),
                details=st.to_dict(),
                safe_message=msg,
            )

        plug_txt = "AC power connected (charging)" if st.charging_state == "charging" else (
            "AC power connected" if st.power_plugged else "battery power par"
        )
        msg = f"Sir, battery {st.percentage} percent hai ({plug_txt})."
        return SystemControlResult(
            request_id=request.request_id,
            operation=request.operation,
            target_reference="system_battery",
            status=SystemControlStatus.SUCCESS_VERIFIED,
            verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
            observed_value_after=st.percentage,
            duration_ms=_ms(),
            details=st.to_dict(),
            safe_message=msg,
        )
