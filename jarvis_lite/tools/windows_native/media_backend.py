"""Optional Windows media transport session inspection and constrained key fallback."""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from typing import Protocol

from jarvis_lite.tools.windows_native.input_api import win32_input_api

VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3


@dataclass(frozen=True)
class RawMediaSession:
    """Observed playback session summary."""

    session_id: str
    app_id: str
    display_name: str
    playback_status: str  # PLAYING, PAUSED, STOPPED, UNKNOWN
    supports_play: bool
    supports_pause: bool
    supports_next: bool
    supports_previous: bool


class MediaBackendProtocol(Protocol):
    """Protocol abstracting media session discovery & transport commands."""

    def is_native_session_api_available(self) -> bool: ...

    def list_sessions(self) -> list[RawMediaSession]: ...

    def control_session(self, session_id: str, action: str) -> tuple[bool, str, str | None]: ...

    def send_global_media_key(self, action: str) -> tuple[bool, str]: ...


class WindowsMediaBackend:
    """Honest WinRT SMTC capability probe with strictly gated Part 2.3 key fallback."""

    def is_native_session_api_available(self) -> bool:
        try:
            return (
                (
                    importlib.util.find_spec("winsdk") is not None
                    and importlib.util.find_spec("winsdk.windows.media.control") is not None
                )
                or (
                    importlib.util.find_spec("winrt") is not None
                    and importlib.util.find_spec("winrt.windows.media.control") is not None
                )
            )
        except ModuleNotFoundError:
            return False

    def list_sessions(self) -> list[RawMediaSession]:
        return []

    def control_session(self, session_id: str, action: str) -> tuple[bool, str, str | None]:
        return (
            False,
            "Native per-application Windows media session APIs are unavailable without optional WinRT bindings.",
            None,
        )

    def send_global_media_key(self, action: str) -> tuple[bool, str]:
        vk_map = {
            "next": VK_MEDIA_NEXT_TRACK,
            "previous": VK_MEDIA_PREV_TRACK,
            "play_pause": VK_MEDIA_PLAY_PAUSE,
        }
        vk = vk_map.get(action.lower())
        if vk is None:
            return False, f"Unsupported global media key action '{action}'."
        out_down = win32_input_api.send_vk_events([(vk, False, True)])
        out_up = win32_input_api.send_vk_events([(vk, True, True)])
        if out_down.success and out_up.success:
            return True, f"Global media key '{action}' submitted via Win32 SendInput."
        return False, "Failed to submit global media key event."
