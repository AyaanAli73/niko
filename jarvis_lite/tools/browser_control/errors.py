"""Browser automation error codes and exception hierarchy (Phase 03, Part 3.1)."""

from __future__ import annotations

from jarvis_lite.tools.errors import ToolError

BROWSER_ERROR_CODES = frozenset(
    {
        "BROWSER_FEATURE_DISABLED",
        "BROWSER_PLAYWRIGHT_MISSING",
        "BROWSER_NOT_FOUND",
        "BROWSER_UNSUPPORTED_CHANNEL",
        "BROWSER_LAUNCH_FAILED",
        "BROWSER_LAUNCH_TIMEOUT",
        "BROWSER_PROFILE_INVALID",
        "BROWSER_PROFILE_LOCKED",
        "BROWSER_SESSION_NOT_ACTIVE",
        "BROWSER_SESSION_DISCONNECTED",
        "BROWSER_PAGE_CLOSED",
        "BROWSER_INVALID_URL",
        "BROWSER_BLOCKED_SCHEME",
        "BROWSER_BLOCKED_TARGET",
        "BROWSER_REDIRECT_BLOCKED",
        "BROWSER_INTERNET_DISABLED",
        "BROWSER_NAVIGATION_TIMEOUT",
        "BROWSER_NAVIGATION_FAILED",
        "BROWSER_HTTP_ERROR",
        "BROWSER_CANCELLED",
        "BROWSER_CLEANUP_FAILED",
        # Media & Tab extensions (Part 3.4)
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
        "TAB_NOT_FOUND",
        "TAB_TARGET_AMBIGUOUS",
        "TAB_INDEX_OUT_OF_RANGE",
        "TAB_LIMIT_REACHED",
        "TAB_CLOSED",
        "TAB_STATE_STALE",
        "TAB_ALREADY_SELECTED",
        "TAB_CLOSE_REQUIRES_CONFIRMATION",
        "TAB_POPUP_BLOCKED",
        "TAB_OPERATION_DISABLED",
        "HISTORY_CANNOT_GO_BACK",
        "HISTORY_CANNOT_GO_FORWARD",
        "HISTORY_NAVIGATION_FAILED",
        "HISTORY_REDIRECT_BLOCKED",
    }
)


class BrowserError(ToolError):
    """Base exception for JARVIS managed and unmanaged browser operations."""

    def __init__(self, message: str, error_code: str = "BROWSER_NAVIGATION_FAILED") -> None:
        super().__init__(message, error_code=error_code)


class BrowserLaunchError(BrowserError):
    """Raised when browser discovery, backend startup, or launch fails."""

    def __init__(self, message: str, error_code: str = "BROWSER_LAUNCH_FAILED") -> None:
        super().__init__(message, error_code=error_code)


class BrowserProfileError(BrowserError):
    """Raised when an isolated profile violates ownership or lock rules."""

    def __init__(self, message: str, error_code: str = "BROWSER_PROFILE_INVALID") -> None:
        super().__init__(message, error_code=error_code)


class BrowserSessionError(BrowserError):
    """Raised when session lifecycle state prevents an operation."""

    def __init__(self, message: str, error_code: str = "BROWSER_SESSION_NOT_ACTIVE") -> None:
        super().__init__(message, error_code=error_code)


class BrowserInvalidUrlError(BrowserError):
    """Raised when an input URL or bare domain fails syntax or scheme validation."""

    def __init__(self, message: str, error_code: str = "BROWSER_INVALID_URL") -> None:
        super().__init__(message, error_code=error_code)


class BrowserBlockedTargetError(BrowserError):
    """Raised when URL host, IP, or redirect target violates security policy."""

    def __init__(self, message: str, error_code: str = "BROWSER_BLOCKED_TARGET") -> None:
        super().__init__(message, error_code=error_code)


class BrowserNavigationError(BrowserError):
    """Raised when navigation fails or times out."""

    def __init__(self, message: str, error_code: str = "BROWSER_NAVIGATION_FAILED") -> None:
        super().__init__(message, error_code=error_code)
