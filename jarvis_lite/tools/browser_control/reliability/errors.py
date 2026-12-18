"""Machine-readable error codes and exceptions for network diagnostics and browser reliability (Phase 03, Part 3.5)."""

from __future__ import annotations

from jarvis_lite.tools.browser_control.errors import BrowserError

RELIABILITY_ERROR_CODES = frozenset(
    {
        # Connectivity & Transport
        "NETWORK_STATE_UNKNOWN",
        "INTERNET_UNAVAILABLE",
        "INTERNET_UNAVAILABLE_LIKELY",
        "DESTINATION_UNREACHABLE",
        "DNS_ERROR",
        "CONNECTION_REFUSED",
        "CONNECTION_RESET",
        "CONNECTION_TIMEOUT",
        "PROXY_CONNECTION_FAILED",
        "TLS_ERROR",
        # HTTP & Website Restrictions
        "HTTP_UNAUTHORIZED",
        "HTTP_FORBIDDEN",
        "HTTP_NOT_FOUND",
        "HTTP_SERVER_ERROR",
        "RATE_LIMITED",
        "LOGIN_REQUIRED",
        "CONSENT_REQUIRED",
        "CAPTCHA_OR_CHALLENGE",
        "CONTENT_UNAVAILABLE",
        "ACCESS_RESTRICTED",
        # Browser / DOM / Result / Media Reliability
        "BROWSER_DISCONNECTED",
        "BROWSER_DRIVER_UNAVAILABLE",
        "PAGE_CLOSED",
        "PAGE_TARGET_CHANGED",
        "DOM_LAYOUT_UNRECOGNIZED",
        "RESULT_STALE",
        "RESULT_AMBIGUOUS",
        "NO_ELIGIBLE_RESULTS",
        "EMPTY_RESULTS_CONFIRMED",
        "MEDIA_NOT_FOUND",
        "MEDIA_BUFFERING",
        "MEDIA_UNAVAILABLE",
        "PLAYBACK_BLOCKED",
        "PLAYBACK_UNVERIFIED",
        "FULLSCREEN_UNAVAILABLE",
        "VIDEO_PAGE_OPENED_PLAYBACK_PENDING",
        "MEDIA_TARGET_STALE",
        "RECOVERY_NOT_AUTHORIZED",
        "STORAGE_INSUFFICIENT",
    }
)


class NetworkError(BrowserError):
    """Base error for network state and external probe diagnostics."""

    def __init__(self, message: str, error_code: str = "NETWORK_STATE_UNKNOWN") -> None:
        super().__init__(message, error_code=error_code)


class DnsError(NetworkError):
    """Raised when hostname resolution fails for an approved destination."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="DNS_ERROR")


class TransportError(NetworkError):
    """Raised when TCP/proxy transport fails or times out."""

    def __init__(self, message: str, error_code: str = "DESTINATION_UNREACHABLE") -> None:
        super().__init__(message, error_code=error_code)


class TlsSecurityError(NetworkError):
    """Raised on TLS/certificate failure without downgrading or ignoring HTTPS validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="TLS_ERROR")


class WebsiteAccessRestrictionError(BrowserError):
    """Raised when login, consent, CAPTCHA, or access blocks require user attention."""

    def __init__(self, message: str, error_code: str = "ACCESS_RESTRICTED") -> None:
        super().__init__(message, error_code=error_code)


class BrowserFailureError(BrowserError):
    """Exception carrying structured BrowserFailure classification details."""

    def __init__(self, message: str, error_code: str = "INTERNAL_ERROR") -> None:
        super().__init__(message, error_code=error_code)
