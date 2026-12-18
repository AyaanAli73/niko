"""JARVIS-owned pressed key and mouse button state tracker with mandatory cleanup."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from jarvis_lite.tools.input_control.models import CleanupStatus, MouseButton
from jarvis_lite.tools.windows_native.input_api import (
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
    MOUSEEVENTF_MIDDLEDOWN,
    MOUSEEVENTF_MIDDLEUP,
    MOUSEEVENTF_RIGHTDOWN,
    MOUSEEVENTF_RIGHTUP,
    SendInputOutcome,
    win32_input_api,
)

_BUTTON_FLAGS = {
    MouseButton.LEFT: (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    MouseButton.RIGHT: (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    MouseButton.MIDDLE: (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


@dataclass
class InputStateTracker:
    """Tracks ONLY inputs pressed by JARVIS so cleanup never releases user-held keys."""

    pressed_owned_keys: list[tuple[int, bool]] = field(default_factory=list)  # (vk, is_extended)
    pressed_owned_mouse_buttons: list[MouseButton] = field(default_factory=list)
    active_operation_id: str | None = None
    active_target: str | None = None
    submitted_event_count: int = 0
    cancellation_requested: bool = False
    _cleanup_blocked: bool = False

    @property
    def cleanup_blocked(self) -> bool:
        return self._cleanup_blocked

    def record_key_down(self, vk: int, is_extended: bool = False) -> None:
        item = (vk, is_extended)
        if item not in self.pressed_owned_keys:
            self.pressed_owned_keys.append(item)

    def record_key_up(self, vk: int, is_extended: bool = False) -> None:
        item = (vk, is_extended)
        if item in self.pressed_owned_keys:
            self.pressed_owned_keys.remove(item)

    def record_mouse_down(self, button: MouseButton) -> None:
        if button not in self.pressed_owned_mouse_buttons:
            self.pressed_owned_mouse_buttons.append(button)

    def record_mouse_up(self, button: MouseButton) -> None:
        if button in self.pressed_owned_mouse_buttons:
            self.pressed_owned_mouse_buttons.remove(button)

    def cleanup(
        self,
        *,
        send_vk_fn: Callable[[list[tuple[int, bool, bool]]], SendInputOutcome] = win32_input_api.send_vk_events,
        send_mouse_fn: Callable[..., SendInputOutcome] = win32_input_api.send_mouse_button,
    ) -> CleanupStatus:
        """Release all owned pressed keys and mouse buttons in reverse order."""
        if not self.pressed_owned_keys and not self.pressed_owned_mouse_buttons:
            return CleanupStatus.NOT_NEEDED

        all_ok = True
        # Release mouse buttons first
        for btn in list(reversed(self.pressed_owned_mouse_buttons)):
            down_f, up_f = _BUTTON_FLAGS[btn]
            out = send_mouse_fn(down_f, up_f, down=False, up=True)
            if out.success:
                self.pressed_owned_mouse_buttons.remove(btn)
            else:
                all_ok = False

        # Release owned keys in LIFO order
        for vk, is_ext in list(reversed(self.pressed_owned_keys)):
            out = send_vk_fn([(vk, True, is_ext)])
            if out.success:
                self.pressed_owned_keys.remove((vk, is_ext))
            else:
                all_ok = False

        if not all_ok:
            self._cleanup_blocked = True
            return CleanupStatus.CLEANUP_FAILED
        return CleanupStatus.COMPLETE
