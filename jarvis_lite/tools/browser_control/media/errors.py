"""Error codes and exception classes for browser media playback controls (Phase 03, Part 3.4)."""

from __future__ import annotations

from jarvis_lite.tools.browser_control.errors import BrowserError

MEDIA_ERROR_CODES = frozenset(
    {
        "MEDIA_PLAYER_NOT_FOUND",
        "MEDIA_TARGET_AMBIGUOUS",
        "MEDIA_UNSUPPORTED_PLAYER",
        "MEDIA_PLAY_FAILED",
        "MEDIA_PAUSE_FAILED",
        "MEDIA_PROGRESS_NOT_VERIFIED",
        "MEDIA_AD_PLAYING_WAIT",
        "MEDIA_FULLSCREEN_UNAVAILABLE",
        "MEDIA_FULLSCREEN_FAILED",
        "MEDIA_VOLUME_INVALID",
        "MEDIA_SEEK_INVALID",
        "MEDIA_SPEED_INVALID",
        "MEDIA_UNVERIFIED_FOCUS_BLOCKED",
        "MEDIA_TIMEOUT",
        "MEDIA_OPERATION_CANCELLED",
        "MEDIA_NO_PLAYABLE_TARGET",
    }
)


class MediaError(BrowserError):
    """Base exception for browser media detection, playback, and state verification."""

    def __init__(self, message: str, error_code: str = "MEDIA_PLAY_FAILED") -> None:
        super().__init__(message, error_code=error_code)


class MediaPlayerNotFoundError(MediaError):
    """Raised when no eligible HTML5/YouTube media player is found on the active page."""

    def __init__(self, message: str, error_code: str = "MEDIA_PLAYER_NOT_FOUND") -> None:
        super().__init__(message, error_code=error_code)


class MediaTargetAmbiguousError(MediaError):
    """Raised when multiple eligible media elements exist without explicit disambiguation."""

    def __init__(self, message: str, error_code: str = "MEDIA_TARGET_AMBIGUOUS") -> None:
        super().__init__(message, error_code=error_code)


class MediaPlaybackError(MediaError):
    """Raised when playback play/pause execution or autoplay fails."""

    def __init__(self, message: str, error_code: str = "MEDIA_PLAY_FAILED") -> None:
        super().__init__(message, error_code=error_code)


class MediaVerificationError(MediaError):
    """Raised when playback/fullscreen/volume/seek state cannot be verified."""

    def __init__(self, message: str, error_code: str = "MEDIA_PROGRESS_NOT_VERIFIED") -> None:
        super().__init__(message, error_code=error_code)


class MediaFullscreenError(MediaError):
    """Raised when Fullscreen API or fullscreen transition fails."""

    def __init__(self, message: str, error_code: str = "MEDIA_FULLSCREEN_FAILED") -> None:
        super().__init__(message, error_code=error_code)


class MediaControlValidationError(MediaError):
    """Raised when volume, seek target, or playback speed violates bounds."""

    def __init__(self, message: str, error_code: str = "MEDIA_VOLUME_INVALID") -> None:
        super().__init__(message, error_code=error_code)
