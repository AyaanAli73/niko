"""Browser HTML5 and YouTube media playback control package (Phase 03, Part 3.4)."""

from jarvis_lite.tools.browser_control.media.errors import (
    MEDIA_ERROR_CODES,
    MediaControlValidationError,
    MediaError,
    MediaFullscreenError,
    MediaPlaybackError,
    MediaPlayerNotFoundError,
    MediaTargetAmbiguousError,
    MediaVerificationError,
)
from jarvis_lite.tools.browser_control.media.media_service import BrowserMediaService
from jarvis_lite.tools.browser_control.media.models import (
    MediaActionResult,
    MediaOperationStatus,
    MediaPlayerKind,
    MediaState,
    MediaType,
    MediaVerificationLevel,
    PlaybackState,
    sanitize_media_state,
)

__all__ = [
    "BrowserMediaService",
    "MEDIA_ERROR_CODES",
    "MediaActionResult",
    "MediaControlValidationError",
    "MediaError",
    "MediaFullscreenError",
    "MediaOperationStatus",
    "MediaPlaybackError",
    "MediaPlayerKind",
    "MediaPlayerNotFoundError",
    "MediaState",
    "MediaTargetAmbiguousError",
    "MediaType",
    "MediaVerificationError",
    "MediaVerificationLevel",
    "PlaybackState",
    "sanitize_media_state",
]
