"""Temporary Win32 RegisterHotKey listener for emergency-stop cancellation."""

from __future__ import annotations

import ctypes
import platform
import threading
from collections.abc import Callable

if platform.system() == "Windows":
    import ctypes.wintypes as wintypes
else:
    wintypes = None  # type: ignore[assignment]

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_REMOVE = 0x0001

ALLOWED_HOTKEYS: dict[str, tuple[int, int]] = {
    "ctrl+alt+f12": (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x7B),  # VK_F12
    "ctrl+alt+pause": (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x13),  # VK_PAUSE
    "ctrl+shift+f12": (MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, 0x7B),
}


class HotkeyListener:
    """Thread-scoped Win32 RegisterHotKey listener active only during armed automation."""

    @staticmethod
    def is_available() -> bool:
        return platform.system() == "Windows" and wintypes is not None

    def __init__(
        self,
        hotkey_spec: str = "ctrl+alt+f12",
        on_triggered: Callable[[], None] | None = None,
    ) -> None:
        self._spec = hotkey_spec.strip().lower()
        self._on_triggered = on_triggered
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready_event = threading.Event()
        self._stop_event = threading.Event()
        self._registered = False
        self._error: str | None = None

    @property
    def is_registered(self) -> bool:
        return self._registered

    @property
    def error(self) -> str | None:
        return self._error

    def start(self, timeout_sec: float = 1.0) -> bool:
        if platform.system() != "Windows" or wintypes is None:
            self._error = "RegisterHotKey is only supported on Windows."
            return False
        if self._spec not in ALLOWED_HOTKEYS:
            self._error = f"Unsupported emergency hotkey '{self._spec}'."
            return False
        if self._thread is not None and self._thread.is_alive():
            return self._registered

        self._ready_event.clear()
        self._stop_event.clear()
        self._registered = False
        self._error = None

        self._thread = threading.Thread(target=self._run_loop, name="jarvis-hotkey", daemon=True)
        self._thread.start()
        self._ready_event.wait(timeout=timeout_sec)
        return self._registered

    def _run_loop(self) -> None:
        try:
            u32 = ctypes.windll.user32  # type: ignore[attr-defined]
            k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            self._thread_id = int(k32.GetCurrentThreadId())
            mods, vk = ALLOWED_HOTKEYS[self._spec]
            hotkey_id = 0x4A4C  # 'JL'

            if not u32.RegisterHotKey(None, hotkey_id, mods, vk):
                self._error = f"RegisterHotKey failed for '{self._spec}' (may already be in use)."
                self._registered = False
                self._ready_event.set()
                return

            self._registered = True
            self._ready_event.set()

            msg = wintypes.MSG()
            while not self._stop_event.is_set():
                has_msg = u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE)
                if has_msg:
                    if msg.message == WM_HOTKEY and int(msg.wParam) == hotkey_id:
                        if self._on_triggered is not None:
                            self._on_triggered()
                    elif msg.message == WM_QUIT:
                        break
                else:
                    self._stop_event.wait(0.05)
        except (AttributeError, OSError) as exc:
            self._error = str(exc)
            self._registered = False
            self._ready_event.set()
        finally:
            if self._registered:
                try:
                    ctypes.windll.user32.UnregisterHotKey(None, 0x4A4C)  # type: ignore[attr-defined]
                except (AttributeError, OSError):
                    pass
                self._registered = False

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread_id is not None and platform.system() == "Windows":
            try:
                ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)  # type: ignore[attr-defined]
            except (AttributeError, OSError):
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
        self._thread_id = None
