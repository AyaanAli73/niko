"""Centralized Win32 monitor enumeration and DPI query adapter via ctypes."""

from __future__ import annotations

import ctypes
import platform
from dataclasses import dataclass

if platform.system() == "Windows":
    import ctypes.wintypes as wintypes
else:
    wintypes = None  # type: ignore[assignment]

MONITORINFOF_PRIMARY = 0x00000001
MONITOR_DEFAULTTONEAREST = 0x00000002
MDT_EFFECTIVE_DPI = 0


if platform.system() == "Windows" and wintypes is not None:
    class _MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]
else:
    _MONITORINFOEXW = None  # type: ignore[assignment,misc]


@dataclass(frozen=True)
class NativeMonitorRecord:
    """Raw monitor geometry and DPI observation."""

    hmonitor: int
    device_name: str
    is_primary: bool
    monitor_rect: tuple[int, int, int, int]
    work_rect: tuple[int, int, int, int]
    dpi_x: int | None = None
    dpi_y: int | None = None


class _Win32MonitorAdapter:
    """Lazy-initialized Win32 monitor adapter."""

    def __init__(self) -> None:
        self._initialized = False
        self._user32 = None
        self._shcore = None

    def _ensure_init(self) -> bool:
        if platform.system() != "Windows" or wintypes is None or _MONITORINFOEXW is None:
            return False
        if self._initialized:
            return self._user32 is not None
        self._initialized = True
        try:
            u32 = ctypes.windll.user32  # type: ignore[attr-defined]
            mon_cb = ctypes.WINFUNCTYPE(
                wintypes.BOOL,
                wintypes.HMONITOR,
                wintypes.HDC,
                ctypes.POINTER(wintypes.RECT),
                wintypes.LPARAM,
            )
            u32.EnumDisplayMonitors.argtypes = [
                wintypes.HDC,
                ctypes.POINTER(wintypes.RECT),
                mon_cb,
                wintypes.LPARAM,
            ]
            u32.EnumDisplayMonitors.restype = wintypes.BOOL
            u32.GetMonitorInfoW.argtypes = [
                wintypes.HMONITOR,
                ctypes.POINTER(_MONITORINFOEXW),
            ]
            u32.GetMonitorInfoW.restype = wintypes.BOOL
            u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            u32.MonitorFromWindow.restype = wintypes.HMONITOR
            self._user32 = u32

            try:
                sh = ctypes.windll.shcore  # type: ignore[attr-defined]
                sh.GetDpiForMonitor.argtypes = [
                    wintypes.HMONITOR,
                    ctypes.c_int,
                    ctypes.POINTER(wintypes.UINT),
                    ctypes.POINTER(wintypes.UINT),
                ]
                sh.GetDpiForMonitor.restype = ctypes.c_long
                self._shcore = sh
            except (AttributeError, OSError):
                self._shcore = None
            return True
        except (AttributeError, OSError):
            self._user32 = None
            return False

    def is_available(self) -> bool:
        return self._ensure_init()

    def enum_monitors(self) -> list[NativeMonitorRecord]:
        if not self._ensure_init():
            return []
        mon_cb = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HMONITOR,
            wintypes.HDC,
            ctypes.POINTER(wintypes.RECT),
            wintypes.LPARAM,
        )
        results: list[NativeMonitorRecord] = []

        def _cb(hmon: int, _hdc: int, _lprc: object, _lparam: int) -> bool:
            info = _MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
            if self._user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                dpi_x: int | None = None
                dpi_y: int | None = None
                if self._shcore is not None:
                    dx = wintypes.UINT(0)
                    dy = wintypes.UINT(0)
                    if self._shcore.GetDpiForMonitor(hmon, MDT_EFFECTIVE_DPI, ctypes.byref(dx), ctypes.byref(dy)) == 0:
                        dpi_x = int(dx.value)
                        dpi_y = int(dy.value)
                results.append(
                    NativeMonitorRecord(
                        hmonitor=int(hmon),
                        device_name=str(info.szDevice),
                        is_primary=bool(info.dwFlags & MONITORINFOF_PRIMARY),
                        monitor_rect=(
                            int(info.rcMonitor.left),
                            int(info.rcMonitor.top),
                            int(info.rcMonitor.right),
                            int(info.rcMonitor.bottom),
                        ),
                        work_rect=(
                            int(info.rcWork.left),
                            int(info.rcWork.top),
                            int(info.rcWork.right),
                            int(info.rcWork.bottom),
                        ),
                        dpi_x=dpi_x,
                        dpi_y=dpi_y,
                    )
                )
            return True

        cb_ref = mon_cb(_cb)
        self._user32.EnumDisplayMonitors(None, None, cb_ref, 0)
        return results

    def monitor_handle_for_window(self, hwnd: int) -> int | None:
        if not self._ensure_init():
            return None
        val = self._user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        return int(val) if val else None


win32_monitor_api = _Win32MonitorAdapter()
