"""Observed search destination and decoded-query verifier (no DOM scraping in Part 3.2)."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlsplit

from jarvis_lite.tools.browser_control.search.models import (
    SearchOutcome,
    SearchProvider,
    SearchVerificationResult,
)

_CONSENT_HOSTS = frozenset(
    {
        "consent.google.com",
        "consent.youtube.com",
        "accounts.google.com",
        "accounts.youtube.com",
    }
)
_ATTENTION_PATH_PREFIXES = ("/consent", "/sorry", "/servicelogin", "/signin", "/challenge")


def verify_search_navigation(
    provider: SearchProvider,
    expected_query: str,
    final_url: str | None,
    *,
    http_status: int | None = None,
) -> SearchVerificationResult:
    """Verify final URL destination and decoded query parameter against requested search."""
    if not final_url or not isinstance(final_url, str):
        return SearchVerificationResult(
            outcome=SearchOutcome.FAILED,
            destination_match=False,
            query_match=False,
            observed_host=None,
            observed_path=None,
            observed_query=None,
            result_content_verified=False,
            error_code="SEARCH_VERIFICATION_UNAVAILABLE",
            message="Managed browser did not report an observable final URL.",
        )

    try:
        parts = urlsplit(final_url)
    except ValueError as exc:
        return SearchVerificationResult(
            outcome=SearchOutcome.SEARCH_DESTINATION_MISMATCH,
            destination_match=False,
            query_match=False,
            observed_host=None,
            observed_path=None,
            observed_query=None,
            result_content_verified=False,
            error_code="SEARCH_URL_INVALID",
            message=f"Could not parse observed final URL: {exc}",
        )

    scheme = (parts.scheme or "").lower()
    host = (parts.hostname or "").lower()
    path = parts.path or "/"

    # Detect consent / login / challenge pages before declaring mismatch
    if host in _CONSENT_HOSTS or any(path.lower().startswith(pref) for pref in _ATTENTION_PATH_PREFIXES):
        reason = "login_or_challenge" if ("accounts." in host or "/sorry" in path.lower() or "/signin" in path.lower()) else "cookie_consent"
        return SearchVerificationResult(
            outcome=SearchOutcome.USER_ATTENTION_REQUIRED,
            destination_match=False,
            query_match=False,
            observed_host=host,
            observed_path=path,
            observed_query=None,
            user_attention_reason=reason,
            result_content_verified=False,
            error_code="SEARCH_USER_ATTENTION_REQUIRED",
            message=f"{provider.display_name} redirected to '{host}{path}', which requires manual user attention ({reason}).",
        )

    allowed_hosts = {h.split(":", 1)[0].lower() for h in provider.allowed_navigation_hosts}
    if scheme != provider.scheme.lower() or host not in allowed_hosts or path != provider.search_path:
        return SearchVerificationResult(
            outcome=SearchOutcome.SEARCH_DESTINATION_MISMATCH,
            destination_match=False,
            query_match=False,
            observed_host=host,
            observed_path=path,
            observed_query=None,
            result_content_verified=False,
            error_code="SEARCH_DESTINATION_MISMATCH",
            message=(
                f"Observed destination '{scheme}://{host}{path}' does not match approved "
                f"{provider.display_name} search endpoint '{provider.scheme}://{provider.canonical_host}{provider.search_path}'."
            ),
        )

    # Check HTTP rate limits / access restrictions cleanly
    if http_status == 429:
        return SearchVerificationResult(
            outcome=SearchOutcome.HTTP_ERROR,
            destination_match=True,
            query_match=False,
            observed_host=host,
            observed_path=path,
            observed_query=None,
            result_content_verified=False,
            error_code="SEARCH_RATE_LIMITED",
            message=f"{provider.display_name} returned HTTP 429 (rate limited). Not retrying automatically.",
        )

    if http_status is not None and http_status >= 400:
        return SearchVerificationResult(
            outcome=SearchOutcome.HTTP_ERROR,
            destination_match=True,
            query_match=False,
            observed_host=host,
            observed_path=path,
            observed_query=None,
            result_content_verified=False,
            error_code="BROWSER_HTTP_ERROR",
            message=f"{provider.display_name} search page returned HTTP status {http_status}.",
        )

    pairs = parse_qsl(parts.query, keep_blank_values=True, encoding="utf-8", errors="replace")
    q_values = [val for key, val in pairs if key == provider.query_parameter_name]

    if not q_values:
        return SearchVerificationResult(
            outcome=SearchOutcome.SEARCH_QUERY_MISMATCH,
            destination_match=True,
            query_match=False,
            observed_host=host,
            observed_path=path,
            observed_query=None,
            result_content_verified=False,
            error_code="SEARCH_QUERY_MISMATCH",
            message=f"Observed {provider.display_name} URL is missing expected query parameter '{provider.query_parameter_name}'.",
        )

    if len(q_values) > 1 and len(set(q_values)) > 1:
        return SearchVerificationResult(
            outcome=SearchOutcome.SEARCH_QUERY_MISMATCH,
            destination_match=True,
            query_match=False,
            observed_host=host,
            observed_path=path,
            observed_query=q_values[0],
            result_content_verified=False,
            error_code="SEARCH_QUERY_MISMATCH",
            message=f"Observed {provider.display_name} URL contains ambiguous duplicate '{provider.query_parameter_name}' parameters.",
        )

    observed_query = q_values[0]
    if observed_query != expected_query:
        return SearchVerificationResult(
            outcome=SearchOutcome.SEARCH_QUERY_MISMATCH,
            destination_match=True,
            query_match=False,
            observed_host=host,
            observed_path=path,
            observed_query=observed_query,
            result_content_verified=False,
            error_code="SEARCH_QUERY_MISMATCH",
            message=(
                f"Observed search query '{observed_query}' differs from requested query '{expected_query}'."
            ),
        )

    return SearchVerificationResult(
        outcome=SearchOutcome.SEARCH_NAVIGATION_VERIFIED,
        destination_match=True,
        query_match=True,
        observed_host=host,
        observed_path=path,
        observed_query=observed_query,
        result_content_verified=False,
        error_code=None,
        message=(
            f"{provider.display_name} search navigation and decoded query verified "
            "(search result contents not inspected in Part 3.2)."
        ),
    )
