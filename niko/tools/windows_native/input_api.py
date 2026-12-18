"""Centralized Win32 SendInput, cursor, key-state, and point-window adapter via ctypes."""

from __future__ import annotations

import ctypes
import platform
from dataclasses import dataclass

if platform.system() == "Windows":
    import ctypes.wintypes as wintypes

    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _fields_ = [
            ("type", wintypes.DWORD),
            ("union", _INPUT_UNION),
        ]
else:
    wintypes = None  # type: ignore[assignment]
    INPUT = None  # type: ignore[assignment,misc]

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x01000
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

WHEEL_DELTA = 120
GA_ROOT = 2
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


@dataclass(frozen=True)
class SendInputOutcome:
    requested: int
    submitted: int
    success: bool


class _Win32InputAdapter:
    """Lazy-initialized Win32 input injection and pointer observation adapter."""

    def __init__(self) -> None:
        self._initialized = False
        self._user32 = None

    def _ensure_init(self) -> bool:
        if platform.system() != "Windows" or wintypes is None or INPUT is None:
            return False
        if self._initialized:
            return self._user32 is not None
        self._initialized = True
        try:
            u32 = ctypes.windll.user32  # type: ignore[attr-defined]
            u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
            u32.SendInput.restype = wintypes.UINT
            u32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
            u32.GetCursorPos.restype = wintypes.BOOL
            u32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
            u32.SetCursorPos.restype = wintypes.BOOL
            u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
            u32.GetAsyncKeyState.restype = ctypes.c_short
            u32.GetDoubleClickTime.argtypes = []
            u32.GetDoubleClickTime.restype = wintypes.UINT
            u32.GetSystemMetrics.argtypes = [ctypes.c_int]
            u32.GetSystemMetrics.restype = ctypes.c_int
            u32.WindowFromPoint.argtypes = [wintypes.POINT]
            u32.WindowFromPoint.restype = wintypes.HWND
            u32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            u32.GetAncestor.restype = wintypes.HWND
            u32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            u32.GetClientRect.restype = wintypes.BOOL
            u32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
            u32.ClientToScreen.restype = wintypes.BOOL
            self._user32 = u32
            return True
        except (AttributeError, OSError):
            self._user32 = None
            return False

    def is_available(self) -> bool:
        return self._ensure_init()

    def get_cursor_pos(self) -> tuple[int, int] | None:
        if not self._ensure_init():
            return None
        pt = wintypes.POINT()
        if not self._user32.GetCursorPos(ctypes.byref(pt)):
            return None
        return (int(pt.x), int(pt.y))

    def set_cursor_pos(self, x: int, y: int) -> bool:
        if not self._ensure_init():
            return False
        return bool(self._user32.SetCursorPos(int(x), int(y)))

    def is_key_pressed_physically(self, vk: int) -> bool:
        if not self._ensure_init():
            return False
        return bool(self._user32.GetAsyncKeyState(int(vk)) & 0x8000)

    def get_double_click_time_ms(self) -> int:
        if not self._ensure_init():
            return 500
        return int(self._user32.GetDoubleClickTime() or 500)

    def get_root_hwnd_at_point(self, x: int, y: int) -> int | None:
        if not self._ensure_init():
            return None
        hwnd = self._user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
        if not hwnd:
            return None
        root = self._user32.GetAncestor(hwnd, GA_ROOT)
        return int(root) if root else int(hwnd)

    def client_origin_on_screen(self, hwnd: int) -> tuple[int, int] | None:
        if not self._ensure_init():
            return None
        pt = wintypes.POINT(0, 0)
        if not self._user32.ClientToScreen(hwnd, ctypes.byref(pt)):
            return None
        return (int(pt.x), int(pt.y))

    def _submit(self, events: list[INPUT]) -> SendInputOutcome:
        if not events:
            return SendInputOutcome(0, 0, True)
        if not self._ensure_init():
            return SendInputOutcome(len(events), 0, False)
        arr = (INPUT * len(events))(*events)
        submitted = int(self._user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)))
        return SendInputOutcome(len(events), submitted, submitted == len(events))

    def send_mouse_button(self, down_flag: int, up_flag: int, *, down: bool = True, up: bool = True) -> SendInputOutcome:
        if not self._ensure_init():
            return SendInputOutcome(0, 0, False)
        events: list[INPUT] = []
        if down:
            events.append(INPUT(type=INPUT_MOUSE, union=_INPUT_UNION(mi=MOUSEINPUT(0, 0, 0, down_flag, 0, 0))))
        if up:
            events.append(INPUT(type=INPUT_MOUSE, union=_INPUT_UNION(mi=MOUSEINPUT(0, 0, 0, up_flag, 0, 0))))
        return self._submit(events)

    def send_mouse_wheel(self, delta: int, *, horizontal: bool = False) -> SendInputOutcome:
        if not self._ensure_init():
            return SendInputOutcome(1, 0, False)
        flag = MOUSEEVENTF_HWHEEL if horizontal else MOUSEEVENTF_WHEEL
        evt = INPUT(type=INPUT_MOUSE, union=_INPUT_UNION(mi=MOUSEINPUT(0, 0, delta & 0xFFFFFFFF, flag, 0, 0)))
        return self._submit([evt])

    def send_vk_events(self, vk_actions: list[tuple[int, bool, bool]]) -> SendInputOutcome:
        """Submit [(vk_code, is_keyup, is_extended), ...]."""
        if not self._ensure_init():
            return SendInputOutcome(len(vk_actions), 0, False)
        events: list[INPUT] = []
        for vk, is_up, is_ext in vk_actions:
            flags = (KEYEVENTF_KEYUP if is_up else 0) | (KEYEVENTF_EXTENDEDKEY if is_ext else 0)
            events.append(INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=KEYBDINPUT(vk, 0, flags, 0, 0))))
        return self._submit(events)

    def send_unicode_units(self, code_units: list[int]) -> SendInputOutcome:
        """Submit UTF-16 code units using KEYEVENTF_UNICODE keydown + keyup pairs."""
        if not code_units:
            return SendInputOutcome(0, 0, True)
        if not self._ensure_init():
            return SendInputOutcome(len(code_units) * 2, 0, False)
        events: list[INPUT] = []
        for unit in code_units:
            events.append(
                INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=KEYBDINPUT(0, unit, KEYEVENTF_UNICODE, 0, 0)))
            )
            events.append(
                INPUT(
                    type=INPUT_KEYBOARD,
                    union=_INPUT_UNION(ki=KEYBDINPUT(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)),
                )
            )
        return self._submit(events)


win32_input_api = _Win32InputAdapter()
