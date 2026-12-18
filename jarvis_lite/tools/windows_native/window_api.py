"""Centralized Win32 User32/DWMAPI window adapter via ctypes."""

from __future__ import annotations

import ctypes
import platform
from dataclasses import dataclass

if platform.system() == "Windows":
    import ctypes.wintypes as wintypes
else:
    wintypes = None  # type: ignore[assignment]

SW_RESTORE = 9
SW_MINIMIZE = 6
SW_MAXIMIZE = 3
SW_SHOW = 5
WM_CLOSE = 0x0010
GW_OWNER = 4
GA_ROOT = 2
DWMWA_CLOAKED = 14
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_MAXIMIZEBOX = 0x00010000
WS_THICKFRAME = 0x00040000
WS_EX_TOOLWINDOW = 0x00000080

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010


@dataclass(frozen=True)
class NativeWindowRecord:
    """Raw native Win32 observation for a single HWND."""

    hwnd: int
    pid: int
    title: str
    class_name: str
    visible: bool
    minimized: bool
    maximized: bool
    cloaked: bool
    rect: tuple[int, int, int, int]  # left, top, right, bottom
    owner_hwnd: int
    is_tool_window: bool
    is_resizable: bool
    is_maximizable: bool


class _Win32WindowAdapter:
    """Lazy-initialized Win32 ctypes wrapper."""

    def __init__(self) -> None:
        self._initialized = False
        self._user32 = None
        self._dwmapi = None

    def _ensure_init(self) -> bool:
        if platform.system() != "Windows" or wintypes is None:
            return False
        if self._initialized:
            return self._user32 is not None

        self._initialized = True
        try:
            u32 = ctypes.windll.user32  # type: ignore[attr-defined]
            enum_cb = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            u32.EnumWindows.argtypes = [enum_cb, wintypes.LPARAM]
            u32.EnumWindows.restype = wintypes.BOOL
            u32.IsWindow.argtypes = [wintypes.HWND]
            u32.IsWindow.restype = wintypes.BOOL
            u32.IsWindowVisible.argtypes = [wintypes.HWND]
            u32.IsWindowVisible.restype = wintypes.BOOL
            u32.IsIconic.argtypes = [wintypes.HWND]
            u32.IsIconic.restype = wintypes.BOOL
            u32.IsZoomed.argtypes = [wintypes.HWND]
            u32.IsZoomed.restype = wintypes.BOOL
            u32.GetForegroundWindow.argtypes = []
            u32.GetForegroundWindow.restype = wintypes.HWND
            u32.GetWindowThreadProcessId.argtypes = [
                wintypes.HWND,
                ctypes.POINTER(wintypes.DWORD),
            ]
            u32.GetWindowThreadProcessId.restype = wintypes.DWORD
            u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            u32.GetWindowTextLengthW.restype = ctypes.c_int
            u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            u32.GetWindowTextW.restype = ctypes.c_int
            u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            u32.GetClassNameW.restype = ctypes.c_int
            u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            u32.GetWindowRect.restype = wintypes.BOOL
            u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
            u32.GetWindow.restype = wintypes.HWND
            u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            u32.GetWindowLongW.restype = ctypes.c_long
            u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
            u32.ShowWindow.restype = wintypes.BOOL
            u32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
            u32.ShowWindowAsync.restype = wintypes.BOOL
            u32.SetForegroundWindow.argtypes = [wintypes.HWND]
            u32.SetForegroundWindow.restype = wintypes.BOOL
            u32.SetWindowPos.argtypes = [
                wintypes.HWND,
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            u32.SetWindowPos.restype = wintypes.BOOL
            u32.PostMessageW.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            u32.PostMessageW.restype = wintypes.BOOL

            self._user32 = u32
            try:
                dwm = ctypes.windll.dwmapi  # type: ignore[attr-defined]
                dwm.DwmGetWindowAttribute.argtypes = [
                    wintypes.HWND,
                    wintypes.DWORD,
                    ctypes.c_void_p,
                    wintypes.DWORD,
                ]
                dwm.DwmGetWindowAttribute.restype = ctypes.c_long
                self._dwmapi = dwm
            except (AttributeError, OSError):
                self._dwmapi = None
            return True
        except (AttributeError, OSError):
            self._user32 = None
            return False

    def is_available(self) -> bool:
        return self._ensure_init()

    def is_window(self, hwnd: int) -> bool:
        if not self._ensure_init():
            return False
        return bool(self._user32.IsWindow(hwnd))

    def get_foreground_hwnd(self) -> int | None:
        if not self._ensure_init():
            return None
        val = self._user32.GetForegroundWindow()
        return int(val) if val else None

    def get_window_pid(self, hwnd: int) -> int | None:
        if not self._ensure_init() or not self.is_window(hwnd):
            return None
        pid = wintypes.DWORD(0)
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value) if pid.value else None

    def inspect_hwnd(self, hwnd: int) -> NativeWindowRecord | None:
        if not self._ensure_init() or not self.is_window(hwnd):
            return None
        pid = self.get_window_pid(hwnd) or 0
        visible = bool(self._user32.IsWindowVisible(hwnd))
        minimized = bool(self._user32.IsIconic(hwnd))
        maximized = bool(self._user32.IsZoomed(hwnd))

        length = int(self._user32.GetWindowTextLengthW(hwnd))
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(min(length + 1, 512))
            self._user32.GetWindowTextW(hwnd, buf, len(buf))
            title = buf.value

        cbuf = ctypes.create_unicode_buffer(256)
        self._user32.GetClassNameW(hwnd, cbuf, len(cbuf))
        class_name = cbuf.value

        rect = wintypes.RECT()
        self._user32.GetWindowRect(hwnd, ctypes.byref(rect))
        owner = int(self._user32.GetWindow(hwnd, GW_OWNER) or 0)
        style = int(self._user32.GetWindowLongW(hwnd, GWL_STYLE))
        exstyle = int(self._user32.GetWindowLongW(hwnd, GWL_EXSTYLE))

        cloaked = False
        if self._dwmapi is not None:
            cloaked_val = wintypes.DWORD(0)
            hr = self._dwmapi.DwmGetWindowAttribute(
                hwnd,
                DWMWA_CLOAKED,
                ctypes.byref(cloaked_val),
                ctypes.sizeof(cloaked_val),
            )
            if hr == 0:
                cloaked = bool(cloaked_val.value)

        return NativeWindowRecord(
            hwnd=int(hwnd),
            pid=pid,
            title=title,
            class_name=class_name,
            visible=visible,
            minimized=minimized,
            maximized=maximized,
            cloaked=cloaked,
            rect=(int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)),
            owner_hwnd=owner,
            is_tool_window=bool(exstyle & WS_EX_TOOLWINDOW),
            is_resizable=bool(style & WS_THICKFRAME),
            is_maximizable=bool(style & WS_MAXIMIZEBOX),
        )

    def enum_top_level_windows(self) -> list[NativeWindowRecord]:
        if not self._ensure_init():
            return []
        enum_cb = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        records: list[NativeWindowRecord] = []

        def _cb(hwnd: int, _lparam: int) -> bool:
            rec = self.inspect_hwnd(int(hwnd))
            if rec is not None:
                records.append(rec)
            return True

        cb_ref = enum_cb(_cb)
        self._user32.EnumWindows(cb_ref, 0)
        return records

    def show_window(self, hwnd: int, cmd: int) -> bool:
        if not self._ensure_init() or not self.is_window(hwnd):
            return False
        return bool(self._user32.ShowWindowAsync(hwnd, cmd))

    def set_foreground(self, hwnd: int) -> bool:
        if not self._ensure_init() or not self.is_window(hwnd):
            return False
        return bool(self._user32.SetForegroundWindow(hwnd))

    def set_window_pos(
        self, hwnd: int, x: int, y: int, width: int, height: int, flags: int = SWP_NOZORDER
    ) -> bool:
        if not self._ensure_init() or not self.is_window(hwnd):
            return False
        return bool(self._user32.SetWindowPos(hwnd, 0, x, y, width, height, flags))

    def post_close(self, hwnd: int) -> bool:
        if not self._ensure_init() or not self.is_window(hwnd):
            return False
        return bool(self._user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))


win32_window_api = _Win32WindowAdapter()
