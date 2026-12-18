"""Structured website page-state classification avoiding fragile article-prose false positives."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from jarvis_lite.tools.browser_control.reliability.models import PageStateClassification

_LOGIN_HOSTS = frozenset({"accounts.google.com", "accounts.youtube.com", "login.live.com"})
_CONSENT_HOSTS = frozenset({"consent.google.com", "consent.youtube.com"})
_LOGIN_PATHS = ("/login", "/signin", "/servicelogin", "/login-required", "/accounts/login")
_CONSENT_PATHS = ("/consent", "/consent-required")
_CHALLENGE_PATHS = ("/sorry", "/challenge", "/captcha")
_BLOCKED_PATHS = ("/blocked", "/blocked-content")


def classify_page_state(
    *,
    url: str | None,
    title: str | None = None,
    http_status: int | None = None,
    landmarks: dict[str, Any] | None = None,
) -> PageStateClassification:
    """Classify page state strictly via host/path/HTTP/structural landmarks (not prose substrings)."""
    lm = landmarks or {}
    parts = urlsplit(url or "")
    host = (parts.hostname or "").lower()
    path = (parts.path or "/").lower()
    low_title = (title or "").strip().lower()

    if http_status == 429:
        return PageStateClassification.RATE_LIMITED
    if http_status == 401:
        return PageStateClassification.LOGIN_REQUIRED
    if http_status == 451:
        return PageStateClassification.ACCESS_FORBIDDEN
    if http_status == 404:
        return PageStateClassification.CONTENT_UNAVAILABLE
    if http_status is not None and http_status >= 500:
        return PageStateClassification.BROWSER_ERROR_PAGE

    # Security interstitial detection
    if lm.get("has_security_interstitial") or host.startswith("chrome-error"):
        return PageStateClassification.BROWSER_SECURITY_WARNING

    # Explicit structural page markers / provider paths (no blind prose scan)
    if (
        host in _LOGIN_HOSTS
        or any(path.startswith(p) for p in _LOGIN_PATHS)
        or (lm.get("has_password_form") and lm.get("requires_auth_landmark"))
    ):
        return PageStateClassification.LOGIN_REQUIRED

    if (
        host in _CONSENT_HOSTS
        or any(path.startswith(p) for p in _CONSENT_PATHS)
        or lm.get("has_consent_dialog")
    ):
        return PageStateClassification.CONSENT_REQUIRED

    if (
        any(path.startswith(p) for p in _CHALLENGE_PATHS)
        or lm.get("has_captcha_widget")
        or ("unusual traffic" in low_title)
        or (low_title == "captcha" or "verify you are human" in low_title)
    ):
        return PageStateClassification.CAPTCHA_OR_CHALLENGE

    if http_status == 403 or any(path.startswith(p) for p in _BLOCKED_PATHS) or lm.get("blocked_content_landmark"):
        return PageStateClassification.ACCESS_FORBIDDEN

    if lm.get("content_unavailable_landmark"):
        return PageStateClassification.CONTENT_UNAVAILABLE

    if lm.get("empty_results_confirmed"):
        return PageStateClassification.EMPTY_RESULTS_CONFIRMED

    if lm.get("layout_unrecognized"):
        return PageStateClassification.LAYOUT_UNRECOGNIZED

    if lm.get("is_search_results_page") or path in {"/search", "/results"}:
        return PageStateClassification.SUPPORTED_SEARCH_PAGE

    if lm.get("has_video_player") or path.startswith("/watch"):
        return PageStateClassification.SUPPORTED_VIDEO_PAGE

    if url and url != "about:blank":
        return PageStateClassification.SUPPORTED_ORDINARY_PAGE

    return PageStateClassification.UNKNOWN
