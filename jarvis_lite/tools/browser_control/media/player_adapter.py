"""Base player adapter interface separating semantic player controls and HTML5 fallbacks."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.tools.browser_control.media.models import MediaPlayerKind


@dataclass(frozen=True)
class PlayerControlHints:
    """Allowlisted semantic control selectors paired with safe HTML5 fallback."""

    adapter_name: str
    player_kind: MediaPlayerKind
    play_selector: str | None = None
    pause_selector: str | None = None
    fullscreen_selector: str | None = None
    exit_fullscreen_selector: str | None = None
    mute_selector: str | None = None


class PlayerAdapter:
    """Abstract adapter interface returning deterministic semantic hints without raw JS generation."""

    def get_control_hints(self, *, player_kind: MediaPlayerKind, url_host: str | None) -> PlayerControlHints:
        raise NotImplementedError
