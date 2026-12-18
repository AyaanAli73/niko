"""YouTube web player adapter using verified semantic controls and ad-state guards."""

from __future__ import annotations

from jarvis_lite.tools.browser_control.media.models import MediaPlayerKind
from jarvis_lite.tools.browser_control.media.player_adapter import (
    PlayerAdapter,
    PlayerControlHints,
)


class YouTubePlayerAdapter(PlayerAdapter):
    """Adapter for YouTube watch/embedded HTML5 players."""

    @staticmethod
    def matches(player_kind: MediaPlayerKind, url_host: str | None) -> bool:
        host = (url_host or "").lower()
        return player_kind == MediaPlayerKind.YOUTUBE or host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}

    def get_control_hints(self, *, player_kind: MediaPlayerKind, url_host: str | None) -> PlayerControlHints:
        return PlayerControlHints(
            adapter_name="YouTubePlayerAdapter",
            player_kind=MediaPlayerKind.YOUTUBE,
            play_selector=".ytp-play-button",
            pause_selector=".ytp-play-button",
            fullscreen_selector=".ytp-fullscreen-button",
            exit_fullscreen_selector=".ytp-fullscreen-button",
            mute_selector=".ytp-mute-button",
        )
