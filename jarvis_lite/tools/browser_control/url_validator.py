"""Strict URL, scheme, domain, credential, and local-network SSRF validation."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit

from jarvis_lite.tools.browser_control.models import UrlValidationResult
from jarvis_lite.tools.browser_control.website_catalog import resolve_website_alias

MAX_URL_LENGTH = 2048

ALLOWED_SCHEMES = frozenset({"http", "https"})

BLOCKED_SCHEMES = frozenset(
    {
        "javascript",
        "data",
        "file",
        "vbscript",
        "blob",
        "about",
        "chrome",
        "chrome-extension",
        "edge",
        "devtools",
        "view-source",
        "ms-settings",
        "mailto",
        "ftp",
    }
)

_CONTROL_OR_UNSAFE_RE = re.compile(r"[\x00-\x1f\x7f`\x0b\x0c]")
_SCHEME_PREFIX_RE = re.compile(r"^\s*([a-zA-Z][a-zA-Z0-9+.\-]*)\s*:", re.IGNORECASE)
_HOST_LABEL_RE = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(?<!-)$")
_BARE_DOMAIN_CANDIDATE_RE = re.compile(
    r"^[A-Za-z0-9\-\.]+\.[A-Za-z\u0080-\uffff]{2,}(?::\d{1,5})?(?:[/?#].*)?$"
)
_CLOUD_METADATA_IPS = frozenset({"169.254.169.254", "100.100.100.200"})


def _classify_host_locality(host: str) -> tuple[bool, bool, str | None]:
    """Return (is_local_or_private, is_forbidden_always, reason)."""
    lowered = host.rstrip(".").lower()
    if not lowered:
        return True, False, "Empty hostname."

    if lowered in {"localhost", "ip6-localhost", "ip6-loopback"} or lowered.endswith(".localhost"):
        return True, False, f"Loopback hostname '{host}' is blocked by local-network policy."

    if lowered in {"metadata.google.internal"}:
        return True, True, f"Cloud metadata host '{host}' is strictly blocked."

    # Check numeric IPv4/IPv6
    stripped_v6 = lowered.strip("[]")
    try:
        ip_obj = ipaddress.ip_address(stripped_v6)
        if str(ip_obj) in _CLOUD_METADATA_IPS:
            return True, True, f"Cloud metadata address '{host}' is strictly blocked."
        if (
            ip_obj.is_loopback
            or ip_obj.is_private
            or ip_obj.is_link_local
            or ip_obj.is_unspecified
            or ip_obj.is_multicast
            or ip_obj.is_reserved
        ):
            return True, False, f"Private, loopback, or reserved IP '{host}' is blocked by default."
        return False, False, None
    except ValueError:
        pass

    if lowered.endswith(".local") or lowered.endswith(".internal"):
        return True, False, f"Internal mDNS/private domain '{host}' is blocked by default."

    return False, False, None


def _validate_parsed_http_url(
    url_text: str,
    *,
    resolution_kind: str,
    allow_local_network: bool,
    allow_test_fixture_loopback: bool,
    allow_http: bool = True,
) -> UrlValidationResult:
    try:
        parts = urlsplit(url_text)
    except ValueError as exc:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            error_code="BROWSER_INVALID_URL",
            message=f"Malformed URL syntax: {exc}",
        )

    scheme = parts.scheme.lower()
    if scheme in BLOCKED_SCHEMES:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            scheme=scheme,
            error_code="BROWSER_BLOCKED_SCHEME",
            message=f"URL scheme '{scheme}:' is blocked for browser security.",
        )

    if scheme not in ALLOWED_SCHEMES:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            scheme=scheme,
            error_code="BROWSER_BLOCKED_SCHEME",
            message=f"Unsupported URL scheme '{scheme or '<none>'}'; only http:// and https:// are permitted.",
        )

    if scheme == "http" and not allow_http:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            scheme=scheme,
            error_code="BROWSER_BLOCKED_SCHEME",
            message="Plain HTTP is disallowed by policy; use https://.",
        )

    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            scheme=scheme,
            error_code="BROWSER_BLOCKED_TARGET",
            message="URLs containing embedded userinfo credentials are rejected.",
        )

    raw_host = parts.hostname
    if not raw_host:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            scheme=scheme,
            error_code="BROWSER_INVALID_URL",
            message="URL must include a valid destination host.",
        )

    try:
        port = parts.port
    except ValueError as exc:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            scheme=scheme,
            error_code="BROWSER_INVALID_URL",
            message=f"Invalid port in URL: {exc}",
        )
    if port is not None and not (1 <= port <= 65535):
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            scheme=scheme,
            error_code="BROWSER_INVALID_URL",
            message="URL port must be between 1 and 65535.",
        )

    # Convert domain to ASCII IDNA to normalize homoglyphs cleanly where valid
    is_ipv6 = ":" in raw_host
    if is_ipv6:
        ascii_host = raw_host.lower()
    else:
        try:
            ascii_host = raw_host.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            return UrlValidationResult(
                valid=False,
                normalized_url=None,
                resolution_kind="rejected",
                scheme=scheme,
                error_code="BROWSER_INVALID_URL",
                message=f"Invalid internationalized domain host: {exc}",
            )

        # Verify non-IP domain labels
        is_ip = False
        try:
            ipaddress.ip_address(ascii_host)
            is_ip = True
        except ValueError:
            pass
        if not is_ip:
            labels = ascii_host.rstrip(".").split(".")
            if any(not _HOST_LABEL_RE.match(lbl) for lbl in labels):
                return UrlValidationResult(
                    valid=False,
                    normalized_url=None,
                    resolution_kind="rejected",
                    scheme=scheme,
                    error_code="BROWSER_INVALID_URL",
                    message=f"Invalid hostname syntax '{raw_host}'.",
                )
            if len(labels) < 2 and ascii_host not in {"localhost"}:
                return UrlValidationResult(
                    valid=False,
                    normalized_url=None,
                    resolution_kind="rejected",
                    scheme=scheme,
                    error_code="BROWSER_INVALID_URL",
                    message=f"Single-label hostname '{raw_host}' is not allowed without explicit local policy.",
                )

    is_local, always_blocked, local_reason = _classify_host_locality(ascii_host)
    if always_blocked:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            host=ascii_host,
            port=port,
            scheme=scheme,
            is_local=True,
            error_code="BROWSER_BLOCKED_TARGET",
            message=local_reason or "Target is strictly blocked.",
        )

    if is_local:
        # Loopback fixture allowance is strictly limited to explicit 127.0.0.1 HTTP test harness
        is_loopback_fixture = allow_test_fixture_loopback and ascii_host == "127.0.0.1"
        if not (allow_local_network or is_loopback_fixture):
            return UrlValidationResult(
                valid=False,
                normalized_url=None,
                resolution_kind="rejected",
                host=ascii_host,
                port=port,
                scheme=scheme,
                is_local=True,
                error_code="BROWSER_BLOCKED_TARGET",
                message=local_reason or f"Local/private host '{raw_host}' is blocked by policy.",
            )

    netloc = f"[{ascii_host}]" if is_ipv6 else ascii_host
    if port is not None:
        netloc = f"{netloc}:{port}"
    path = parts.path or "/"
    normalized = urlunsplit((scheme, netloc, path, parts.query, parts.fragment))

    return UrlValidationResult(
        valid=True,
        normalized_url=normalized,
        resolution_kind=resolution_kind,
        host=ascii_host,
        port=port,
        scheme=scheme,
        is_local=is_local,
        message=f"Validated {resolution_kind} target '{normalized}'.",
    )


def validate_navigation_target(
    raw_target: str,
    *,
    allow_local_network: bool = False,
    allow_test_fixture_loopback: bool = False,
    allow_http: bool = True,
) -> UrlValidationResult:
    """Validate and normalize a URL, curated website alias, or valid bare domain."""
    if not isinstance(raw_target, str):
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            error_code="BROWSER_INVALID_URL",
            message="Target must be a string.",
        )

    candidate = raw_target.strip()
    if not candidate:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            error_code="BROWSER_INVALID_URL",
            message="Target URL or website name cannot be empty.",
        )

    if len(candidate) > MAX_URL_LENGTH:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            error_code="BROWSER_INVALID_URL",
            message=f"URL exceeds maximum permitted length ({MAX_URL_LENGTH} characters).",
        )

    if _CONTROL_OR_UNSAFE_RE.search(candidate):
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            error_code="BROWSER_INVALID_URL",
            message="URL contains invalid control characters or backticks.",
        )

    # Check scheme prefix FIRST (ignoring whitespace obfuscation like 'java\tscript:' already caught, or leading chars)
    compact_scheme_check = re.sub(r"\s+", "", candidate)
    scheme_m = _SCHEME_PREFIX_RE.match(compact_scheme_check)
    if scheme_m:
        sch = scheme_m.group(1).lower()
        if sch in BLOCKED_SCHEMES:
            return UrlValidationResult(
                valid=False,
                normalized_url=None,
                resolution_kind="rejected",
                scheme=sch,
                error_code="BROWSER_BLOCKED_SCHEME",
                message=f"Blocked URI scheme '{sch}:' is not allowed.",
            )
        if sch in ALLOWED_SCHEMES:
            if any(ch.isspace() for ch in candidate):
                return UrlValidationResult(
                    valid=False,
                    normalized_url=None,
                    resolution_kind="rejected",
                    scheme=sch,
                    error_code="BROWSER_INVALID_URL",
                    message="URLs must not contain unencoded whitespace.",
                )
            return _validate_parsed_http_url(
                candidate,
                resolution_kind="url",
                allow_local_network=allow_local_network,
                allow_test_fixture_loopback=allow_test_fixture_loopback,
                allow_http=allow_http,
            )
        # Disallow unknown explicit schemes such as jarvis:, custom-app:, etc. unless host:port (e.g. localhost:8080 or 127.0.0.1:8080)
        if ":" in candidate and not re.match(r"^[A-Za-z0-9\.\-]+:\d+(?:[/?#].*)?$", candidate):
            return UrlValidationResult(
                valid=False,
                normalized_url=None,
                resolution_kind="rejected",
                scheme=sch,
                error_code="BROWSER_BLOCKED_SCHEME",
                message=f"Unsupported URI scheme '{sch}:'; only http:// and https:// are supported.",
            )

    # Check curated website aliases (fixed catalog only)
    alias_entry = resolve_website_alias(candidate)
    if alias_entry is not None:
        return _validate_parsed_http_url(
            alias_entry.url,
            resolution_kind="website_alias",
            allow_local_network=allow_local_network,
            allow_test_fixture_loopback=allow_test_fixture_loopback,
            allow_http=allow_http,
        )

    # Free-form multi-word text is NOT a bare domain or URL (Part 3.2 handles search)
    if any(ch.isspace() for ch in candidate):
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            error_code="BROWSER_INVALID_URL",
            message=f"'{candidate}' is not a valid URL or known website alias (web search is scheduled for Part 3.2).",
        )

    # Explicit localhost / 127.0.0.1[:port] without scheme
    if re.match(r"^(?:localhost|127\.0\.0\.1)(?::\d{1,5})?(?:[/?#].*)?$", candidate, re.IGNORECASE):
        return _validate_parsed_http_url(
            f"http://{candidate}",
            resolution_kind="domain",
            allow_local_network=allow_local_network,
            allow_test_fixture_loopback=allow_test_fixture_loopback,
            allow_http=allow_http,
        )

    if _BARE_DOMAIN_CANDIDATE_RE.match(candidate):
        return _validate_parsed_http_url(
            f"https://{candidate}",
            resolution_kind="domain",
            allow_local_network=allow_local_network,
            allow_test_fixture_loopback=allow_test_fixture_loopback,
            allow_http=allow_http,
        )

    return UrlValidationResult(
        valid=False,
        normalized_url=None,
        resolution_kind="rejected",
        error_code="BROWSER_INVALID_URL",
        message=f"Could not resolve '{candidate}' as a valid domain or supported website alias.",
    )


def validate_redirect_url(
    redirect_url: str,
    *,
    allow_local_network: bool = False,
    allow_test_fixture_loopback: bool = False,
) -> UrlValidationResult:
    """Validate an observed or in-flight HTTP redirect destination."""
    if not redirect_url or not isinstance(redirect_url, str):
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            error_code="BROWSER_REDIRECT_BLOCKED",
            message="Empty or malformed redirect target.",
        )
    res = _validate_parsed_http_url(
        redirect_url.strip(),
        resolution_kind="url",
        allow_local_network=allow_local_network,
        allow_test_fixture_loopback=allow_test_fixture_loopback,
        allow_http=True,
    )
    if not res.valid:
        return UrlValidationResult(
            valid=False,
            normalized_url=None,
            resolution_kind="rejected",
            host=res.host,
            port=res.port,
            scheme=res.scheme,
            is_local=res.is_local,
            error_code="BROWSER_REDIRECT_BLOCKED",
            message=f"Redirect destination blocked: {res.message}",
        )
    return res
