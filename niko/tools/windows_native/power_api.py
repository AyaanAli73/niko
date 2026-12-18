"""Native Windows read-only power-status inspection and restricted power sink."""

from __future__ import annotations

import ctypes
import platform
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class WindowsSystemPowerRaw:
    """Raw Windows GetSystemPowerStatus observation."""

    ac_line_status: int  # 0=offline(battery), 1=online(AC), 255=unknown
    battery_flag: int  # bit 8=charging, 128=no battery, 255=unknown
    battery_life_percent: int  # 0..100 or 255=unknown
    system_status_flag: int  # 1=battery saver active
    battery_life_time_sec: int  # seconds or 0xFFFFFFFF=unknown


class PowerNativeBackendProtocol(Protocol):
    """Protocol abstracting OS power status & restricted power requests."""

    def get_system_power_status(self) -> WindowsSystemPowerRaw | None: ...

    def execute_power_transition(self, action: str) -> tuple[bool, str]: ...


def read_windows_system_power_status() -> WindowsSystemPowerRaw | None:
    if platform.system() != "Windows":
        return None
    from ctypes import wintypes

    class _SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", wintypes.BYTE),
            ("BatteryFlag", wintypes.BYTE),
            ("BatteryLifePercent", wintypes.BYTE),
            ("SystemStatusFlag", wintypes.BYTE),
            ("BatteryLifeTime", wintypes.DWORD),
            ("BatteryFullLifeTime", wintypes.DWORD),
        ]

    st = _SYSTEM_POWER_STATUS()
    ok = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st))
    if not ok:
        return None
    return WindowsSystemPowerRaw(
        ac_line_status=int(st.ACLineStatus),
        battery_flag=int(st.BatteryFlag),
        battery_life_percent=int(st.BatteryLifePercent),
        system_status_flag=int(st.SystemStatusFlag),
        battery_life_time_sec=int(st.BatteryLifeTime),
    )


class WindowsPowerBackend:
    """Read-only Windows power status with non-destructive safe defaults."""

    def get_system_power_status(self) -> WindowsSystemPowerRaw | None:
        return read_windows_system_power_status()

    def execute_power_transition(self, action: str) -> tuple[bool, str]:
        """Disruptive OS transitions remain intentionally disabled in Part 2.4."""
        return (
            False,
            f"Restricted power execution ('{action}') is disabled in Part 2.4 until Phase 10 security engine.",
        )
