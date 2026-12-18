"""Centralized Playwright/Chromium/socket/SSL native exception mapping."""

from __future__ import annotations

import socket
import ssl
from dataclasses import dataclass

from jarvis_lite.tools.browser_control.reliability.models import FailureCategory


@dataclass(frozen=True)
class MappedException:
    category: FailureCategory
    error_code: str
    summary: str
    retryable_read_only: bool = False


def map_native_browser_exception(exc: BaseException | str) -> MappedException:
    """Map Playwright/Chromium/network exception types and messages centrally."""
    if isinstance(exc, str):
        exc_type = "Error"
        msg = exc
    else:
        exc_type = type(exc).__name__
        msg = str(exc)

    low = msg.lower()

    if isinstance(exc, ssl.SSLError) or any(
        tok in low
        for tok in (
            "err_cert_",
            "err_ssl_",
            "ssl_error",
            "certificate verify failed",
            "cert_authority_invalid",
            "cert_date_invalid",
            "cert_common_name_invalid",
        )
    ):
        return MappedException(
            category=FailureCategory.TLS,
            error_code="TLS_ERROR",
            summary="TLS certificate or secure handshake validation failed.",
            retryable_read_only=False,
        )

    if isinstance(exc, socket.gaierror) or any(
        tok in low for tok in ("err_name_not_resolved", "err_name_resolution_failed", "getaddrinfo failed")
    ):
        return MappedException(
            category=FailureCategory.DNS,
            error_code="DNS_ERROR",
            summary="Destination hostname could not be resolved via DNS.",
            retryable_read_only=False,
        )

    if any(tok in low for tok in ("err_proxy_", "proxy connection failed", "err_tunnel_connection_failed")):
        return MappedException(
            category=FailureCategory.TRANSPORT,
            error_code="PROXY_CONNECTION_FAILED",
            summary="Browser could not establish connection through configured proxy.",
            retryable_read_only=False,
        )

    if isinstance(exc, ConnectionRefusedError) or "err_connection_refused" in low:
        return MappedException(
            category=FailureCategory.TRANSPORT,
            error_code="CONNECTION_REFUSED",
            summary="Destination actively refused connection.",
            retryable_read_only=False,
        )

    if isinstance(exc, ConnectionResetError) or any(
        tok in low for tok in ("err_connection_reset", "err_connection_closed", "err_connection_aborted")
    ):
        return MappedException(
            category=FailureCategory.TRANSPORT,
            error_code="CONNECTION_RESET",
            summary="Network connection was reset or closed unexpectedly.",
            retryable_read_only=True,
        )

    if any(tok in low for tok in ("err_internet_disconnected", "network is down")):
        return MappedException(
            category=FailureCategory.NETWORK,
            error_code="INTERNET_UNAVAILABLE_LIKELY",
            summary="Browser reported network/internet disconnected.",
            retryable_read_only=False,
        )

    if any(
        tok in low
        for tok in ("err_address_unreachable", "err_network_unreachable", "err_network_changed", "err_name_not_resolved")
    ):
        return MappedException(
            category=FailureCategory.NETWORK,
            error_code="DESTINATION_UNREACHABLE",
            summary="Destination host or network path was unreachable.",
            retryable_read_only=False,
        )

    if isinstance(exc, (TimeoutError, socket.timeout)) or any(
        tok in low for tok in ("err_timed_out", "err_connection_timed_out", "timed out", "timeout")
    ):
        code = "CONNECTION_TIMEOUT" if "connection_timed_out" in low else "TIMEOUT"
        return MappedException(
            category=FailureCategory.TIMEOUT,
            error_code=code,
            summary="Operation exceeded allowed timeout.",
            retryable_read_only=True,
        )

    if any(
        tok in low
        for tok in (
            "target page, context or browser has been closed",
            "browser has been closed",
            "context has been closed",
            "connection closed while reading from the driver",
        )
    ):
        return MappedException(
            category=FailureCategory.BROWSER_LIFECYCLE,
            error_code="BROWSER_DISCONNECTED",
            summary="Managed browser session disconnected or closed externally.",
            retryable_read_only=False,
        )

    if "target closed" in low or "page has been closed" in low:
        return MappedException(
            category=FailureCategory.PAGE_LIFECYCLE,
            error_code="PAGE_CLOSED",
            summary="Target managed browser page was closed.",
            retryable_read_only=False,
        )

    return MappedException(
        category=FailureCategory.UNKNOWN,
        error_code="INTERNAL_ERROR" if exc_type in {"RuntimeError", "ValueError", "TypeError"} else "BROWSER_NAVIGATION_FAILED",
        summary=f"Unclassified browser failure ({exc_type}).",
        retryable_read_only=False,
    )
