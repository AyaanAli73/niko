"""Unmanaged system default browser URL opener using Python's stdlib webbrowser."""

from __future__ import annotations

import time
import webbrowser
from typing import Callable

from jarvis_lite.tools.browser_control.models import (
    BrowserBackendType,
    BrowserMode,
    BrowserNavigationResult,
    BrowserNavigationStatus,
    BrowserVerificationLevel,
)


class WebBrowserFallbackBackend:
    """Explicitly unverified fallback opening safe URLs in the user's normal default browser."""

    def __init__(self, opener: Callable[[str], bool] | None = None) -> None:
        self._opener = opener or (lambda url: bool(webbrowser.open(url, new=2, autoraise=True)))

    def open_url(self, *, requested_input: str, validated_url: str) -> BrowserNavigationResult:
        t0 = time.perf_counter()
        try:
            launched = bool(self._opener(validated_url))
        except Exception as exc:  # noqa: BLE001
            return BrowserNavigationResult(
                status=BrowserNavigationStatus.FAILED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.NORMAL_DEFAULT,
                backend=BrowserBackendType.WEBBROWSER_FALLBACK,
                session_id=None,
                page_id=None,
                requested_input=requested_input,
                resolved_url=validated_url,
                final_url=None,
                page_title=None,
                http_status=None,
                redirected=False,
                error_code="BROWSER_LAUNCH_FAILED",
                message=f"Failed to hand URL to system default browser: {exc}",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        dur = round((time.perf_counter() - t0) * 1000.0, 2)
        if not launched:
            return BrowserNavigationResult(
                status=BrowserNavigationStatus.FAILED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.NORMAL_DEFAULT,
                backend=BrowserBackendType.WEBBROWSER_FALLBACK,
                session_id=None,
                page_id=None,
                requested_input=requested_input,
                resolved_url=validated_url,
                final_url=None,
                page_title=None,
                http_status=None,
                redirected=False,
                error_code="BROWSER_LAUNCH_FAILED",
                message="System default browser returned False when asked to open the URL.",
                duration_ms=dur,
            )

        return BrowserNavigationResult(
            status=BrowserNavigationStatus.NAVIGATION_REQUESTED,
            verification_level=BrowserVerificationLevel.REQUESTED_ONLY,
            mode=BrowserMode.NORMAL_DEFAULT,
            backend=BrowserBackendType.WEBBROWSER_FALLBACK,
            session_id=None,
            page_id=None,
            requested_input=requested_input,
            resolved_url=validated_url,
            final_url=None,
            page_title=None,
            http_status=None,
            redirected=False,
            warnings=(
                "Opened via unmanaged system default browser; page load, final URL, and title cannot be verified.",
            ),
            message=f"Requested the system default browser to open '{validated_url}' (page load unverified).",
            duration_ms=dur,
        )
