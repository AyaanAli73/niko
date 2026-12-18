"""Emergency-stop coordination combining Win32 RegisterHotKey, corner fail-safe, and cancellation token."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from jarvis_lite.tools.input_control.coordinates import is_in_failsafe_corner
from jarvis_lite.tools.window_management.models import MonitorInfo
from jarvis_lite.tools.windows_native.hotkey_api import HotkeyListener
from jarvis_lite.tools.windows_native.input_api import win32_input_api


class EmergencyStopController:
    """Coordinates temporary hotkey registration, corner fail-safe, and active cancellation."""

    def __init__(
        self,
        *,
        hotkey_spec: str = "ctrl+alt+f12",
        enabled: bool = True,
        corner_failsafe_enabled: bool = True,
        listener_factory: Callable[..., HotkeyListener] = HotkeyListener,
        cursor_pos_fn: Callable[[], tuple[int, int] | None] = win32_input_api.get_cursor_pos,
    ) -> None:
        self._hotkey_spec = hotkey_spec
        self._enabled = enabled
        self._corner_enabled = corner_failsafe_enabled
        self._listener_factory = listener_factory
        self._cursor_pos = cursor_pos_fn

        self._lock = threading.Lock()
        self._active_token: threading.Event | None = None
        self._listener: HotkeyListener | None = None
        self._triggered_at_monotonic: float | None = None

    @property
    def hotkey_spec(self) -> str:
        return self._hotkey_spec

    @property
    def triggered_at_monotonic(self) -> float | None:
        return self._triggered_at_monotonic

    def arm(self, token: threading.Event) -> tuple[bool, str | None]:
        """Arm emergency stop for an active input operation."""
        with self._lock:
            self._active_token = token
            self._triggered_at_monotonic = None
            if not self._enabled:
                return True, None
            listener = self._listener_factory(
                hotkey_spec=self._hotkey_spec,
                on_triggered=self.trigger_stop,
            )
            ok = listener.start()
            if ok:
                self._listener = listener
                return True, None
            err = listener.error or "Failed to register emergency-stop hotkey."
            listener.stop()
            return False, err

    def disarm(self) -> None:
        """Unregister temporary emergency hotkey and clear active token."""
        with self._lock:
            if self._listener is not None:
                self._listener.stop()
                self._listener = None
            self._active_token = None

    def trigger_stop(self) -> bool:
        """Trigger emergency cancellation; return True if an operation was active."""
        with self._lock:
            self._triggered_at_monotonic = time.monotonic()
            if self._active_token is not None:
                self._active_token.set()
                return True
            return False

    def check_corner_failsafe(
        self, monitors: list[MonitorInfo], token: threading.Event | None = None
    ) -> bool:
        """Return True and set token if cursor entered the fail-safe corner."""
        if not self._corner_enabled or not monitors:
            return False
        pos = self._cursor_pos()
        if pos is None:
            return False
        if is_in_failsafe_corner(pos[0], pos[1], monitors):
            if token is not None:
                token.set()
            self.trigger_stop()
            return True
        return False
