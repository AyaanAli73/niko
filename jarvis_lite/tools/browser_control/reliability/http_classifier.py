"""Main-frame HTTP response classification and conservative Retry-After parsing."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.tools.browser_control.reliability.models import (
    FailureCategory,
    PageStateClassification,
)


@dataclass(frozen=True)
class HttpClassification:
    status: int
    category: FailureCategory | None
    error_code: str | None
    page_state: PageStateClassification
    retryable_read_only: bool
    requires_user_attention: bool
    retry_after_seconds: int | None
    summary: str


def parse_retry_after_seconds(raw_header: str | None) -> int | None:
    """Conservatively parse integer Retry-After seconds (max 3600s); return None if absent/untrusted."""
    if not raw_header or not isinstance(raw_header, str):
        return None
    txt = raw_header.strip()
    if txt.isdigit():
        val = int(txt)
        if 0 <= val <= 3600:
            return val
    return None


def classify_http_status(
    status: int | None,
    *,
    retry_after_header: str | None = None,
) -> HttpClassification | None:
    """Classify an actual main-navigation HTTP status code without fabricating missing status."""
    if status is None:
        return None
    if 200 <= status < 300:
        return HttpClassification(
            status=status,
            category=None,
            error_code=None,
            page_state=PageStateClassification.SUPPORTED_ORDINARY_PAGE,
            retryable_read_only=False,
            requires_user_attention=False,
            retry_after_seconds=None,
            summary=f"HTTP {status} response observed (requires page/destination verification).",
        )
    if 300 <= status < 400:
        return HttpClassification(
            status=status,
            category=None,
            error_code=None,
            page_state=PageStateClassification.LOADING,
            retryable_read_only=False,
            requires_user_attention=False,
            retry_after_seconds=None,
            summary=f"HTTP {status} redirect observed.",
        )

    retry_after = parse_retry_after_seconds(retry_after_header)
    if status == 401:
        return HttpClassification(
            status=status,
            category=FailureCategory.ACCESS_RESTRICTION,
            error_code="HTTP_UNAUTHORIZED",
            page_state=PageStateClassification.LOGIN_REQUIRED,
            retryable_read_only=False,
            requires_user_attention=True,
            retry_after_seconds=retry_after,
            summary="HTTP 401 authentication required by destination website.",
        )
    if status == 403:
        return HttpClassification(
            status=status,
            category=FailureCategory.HTTP,
            error_code="HTTP_FORBIDDEN",
            page_state=PageStateClassification.ACCESS_FORBIDDEN,
            retryable_read_only=False,
            requires_user_attention=True,
            retry_after_seconds=retry_after,
            summary="HTTP 403 access forbidden by destination server (exact policy reason unconfirmed).",
        )
    if status == 404:
        return HttpClassification(
            status=status,
            category=FailureCategory.HTTP,
            error_code="HTTP_NOT_FOUND",
            page_state=PageStateClassification.CONTENT_UNAVAILABLE,
            retryable_read_only=False,
            requires_user_attention=False,
            retry_after_seconds=None,
            summary="HTTP 404 requested resource not found on destination website.",
        )
    if status == 408:
        return HttpClassification(
            status=status,
            category=FailureCategory.TIMEOUT,
            error_code="TIMEOUT",
            page_state=PageStateClassification.BROWSER_ERROR_PAGE,
            retryable_read_only=True,
            requires_user_attention=False,
            retry_after_seconds=retry_after,
            summary="HTTP 408 server reported request timeout.",
        )
    if status == 429:
        return HttpClassification(
            status=status,
            category=FailureCategory.ACCESS_RESTRICTION,
            error_code="RATE_LIMITED",
            page_state=PageStateClassification.RATE_LIMITED,
            retryable_read_only=False,
            requires_user_attention=True,
            retry_after_seconds=retry_after,
            summary="HTTP 429 rate limited; automatic retries halted.",
        )
    if status == 451:
        return HttpClassification(
            status=status,
            category=FailureCategory.ACCESS_RESTRICTION,
            error_code="ACCESS_RESTRICTED",
            page_state=PageStateClassification.ACCESS_FORBIDDEN,
            retryable_read_only=False,
            requires_user_attention=False,
            retry_after_seconds=None,
            summary="HTTP 451 content unavailable for legal reasons.",
        )
    if status in {500, 502, 503, 504}:
        return HttpClassification(
            status=status,
            category=FailureCategory.HTTP,
            error_code="HTTP_SERVER_ERROR",
            page_state=PageStateClassification.BROWSER_ERROR_PAGE,
            retryable_read_only=status in {502, 503, 504},
            requires_user_attention=False,
            retry_after_seconds=retry_after,
            summary=f"HTTP {status} upstream server/gateway error.",
        )
    return HttpClassification(
        status=status,
        category=FailureCategory.HTTP,
        error_code="BROWSER_HTTP_ERROR",
        page_state=PageStateClassification.BROWSER_ERROR_PAGE,
        retryable_read_only=False,
        requires_user_attention=False,
        retry_after_seconds=retry_after,
        summary=f"HTTP {status} error response received.",
    )
