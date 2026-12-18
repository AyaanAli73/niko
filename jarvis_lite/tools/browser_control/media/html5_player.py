"""Generic HTML5 <video> and <audio> player adapter."""

from __future__ import annotations

from jarvis_lite.tools.browser_control.media.models import MediaPlayerKind
from jarvis_lite.tools.browser_control.media.player_adapter import (
    PlayerAdapter,
    PlayerControlHints,
)


class Html5PlayerAdapter(PlayerAdapter):
    """Fallback adapter for standard HTML5 video and audio players."""

    def get_control_hints(self, *, player_kind: MediaPlayerKind, url_host: str | None) -> PlayerControlHints:
        return PlayerControlHints(
            adapter_name="Html5PlayerAdapter",
            player_kind=player_kind,
            play_selector="[data-jarvis-media-control='play']",
            pause_selector="[data-jarvis-media-control='pause']",
            fullscreen_selector="[data-jarvis-media-control='fullscreen']",
            exit_fullscreen_selector="[data-jarvis-media-control='exit-fullscreen']",
            mute_selector="[data-jarvis-media-control='mute']",
        )
