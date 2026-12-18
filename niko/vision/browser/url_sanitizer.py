"""URL sanitization and restricted browser-internal page filtering (Part 8.2)."""

from __future__ import annotations

from urllib.parse import urlsplit

_BLOCKED_SCHEMES = frozenset(
    {
        "chrome",
        "edge",
        "about",
        "chrome-extension",
        "extension",
        "devtools",
        "view-source",
        "javascript",
        "data",
        "blob",
    }
)


def is_restricted_browser_url(raw_url: str, *, allow_local_fixture_http: bool = True) -> tuple[bool, str]:
    """Reject internal browser pages, extension pages, file:// URLs, and unsafe schemes."""
    url = (raw_url or "").strip()
    if not url:
        return True, "Empty page URL."
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme in _BLOCKED_SCHEMES:
        return True, f"Restricted browser scheme '{scheme}://' cannot be observed."
    if scheme == "file":
        return True, "Direct file:// URLs are restricted from browser observation."
    if scheme not in {"http", "https"}:
        return True, f"Unsupported URL scheme '{scheme}'."
    host = (parts.hostname or "").lower()
    if scheme == "http" and host not in {"127.0.0.1", "localhost", "::1"} and not allow_local_fixture_http:
        return True, "Non-local HTTP URLs are restricted."
    return False, ""


def sanitize_browser_url(raw_url: str, *, max_length: int = 240) -> tuple[str, str]:
    """Return (sanitized_url_without_userinfo_or_query, origin)."""
    url = (raw_url or "").strip()
    if not url:
        return "", ""
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    host = (parts.hostname or "").lower()
    port = f":{parts.port}" if parts.port else ""
    origin = f"{scheme}://{host}{port}" if scheme and host else ""
    path = parts.path or "/"
    sanitized = f"{origin}{path}" if origin else path
    if len(sanitized) > max_length:
        sanitized = sanitized[: max_length - 3] + "..."
    return sanitized, origin
