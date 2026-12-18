"""Deterministic single-pass URL builder for fixed search providers."""

from __future__ import annotations

from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit

from jarvis_lite.tools.browser_control.search.errors import SearchUrlError
from jarvis_lite.tools.browser_control.search.models import SearchProvider
from jarvis_lite.tools.browser_control.url_validator import (
    MAX_URL_LENGTH,
    validate_navigation_target,
)


def build_search_url(
    provider: SearchProvider,
    literal_query: str,
    *,
    max_url_length: int = MAX_URL_LENGTH,
    allow_test_fixture_loopback: bool = False,
) -> str:
    """Construct and validate a fixed-destination search URL, encoding query text exactly once."""
    if not isinstance(literal_query, str) or not literal_query.strip():
        raise SearchUrlError("Cannot build search URL from empty query.", error_code="SEARCH_QUERY_MISSING")

    try:
        encoded_params = urlencode(
            {provider.query_parameter_name: literal_query},
            doseq=False,
            encoding="utf-8",
            errors="strict",
            quote_via=quote_plus,
        )
    except Exception as exc:
        raise SearchUrlError(
            f"Failed to URL-encode search query cleanly: {exc}",
            error_code="SEARCH_QUERY_ENCODING_FAILED",
        ) from exc

    candidate_url = urlunsplit(
        (
            provider.scheme,
            provider.canonical_host,
            provider.search_path,
            encoded_params,
            "",
        )
    )

    if len(candidate_url) > max_url_length:
        raise SearchUrlError(
            f"Constructed search URL length ({len(candidate_url)}) exceeds limit ({max_url_length}).",
            error_code="SEARCH_URL_INVALID",
        )

    # Validate final destination via Part 3.1 URL validator
    validation = validate_navigation_target(
        candidate_url,
        allow_local_network=False,
        allow_test_fixture_loopback=allow_test_fixture_loopback,
        allow_http=allow_test_fixture_loopback,
    )
    if not validation.valid or not validation.normalized_url:
        raise SearchUrlError(
            validation.message or "Constructed search URL failed browser destination safety validation.",
            error_code="SEARCH_URL_INVALID",
        )

    # Enforce strict provider host, path, and single query-parameter immutability
    parts = urlsplit(validation.normalized_url)
    expected_host = provider.canonical_host.split(":", 1)[0].lower()
    if parts.scheme.lower() != provider.scheme.lower() or (parts.hostname or "").lower() != expected_host:
        raise SearchUrlError(
            "Search URL host or scheme mutated unexpectedly.",
            error_code="SEARCH_DESTINATION_MISMATCH",
        )
    if parts.path != provider.search_path or parts.fragment:
        raise SearchUrlError(
            "Search URL path or fragment mutated unexpectedly.",
            error_code="SEARCH_URL_INVALID",
        )

    decoded_pairs = parse_qsl(parts.query, keep_blank_values=True, encoding="utf-8", errors="strict")
    if len(decoded_pairs) != 1 or decoded_pairs[0][0] != provider.query_parameter_name:
        raise SearchUrlError(
            "Search URL query parameter integrity check failed.",
            error_code="SEARCH_URL_INVALID",
        )

    return validation.normalized_url


def verify_encoded_roundtrip(url: str, query_parameter_name: str, expected_query: str) -> tuple[bool, str | None]:
    """Verify URL query parameter decodes back to the exact expected literal query."""
    parts = urlsplit(url)
    pairs = parse_qsl(parts.query, keep_blank_values=True, encoding="utf-8", errors="strict")
    matches = [v for k, v in pairs if k == query_parameter_name]
    if len(matches) != 1:
        return False, matches[0] if matches else None
    return matches[0] == expected_query, matches[0]
