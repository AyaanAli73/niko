"""Unit tests for observed destination and decoded-query verification."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.browser_control.search.models import SearchOutcome
from jarvis_lite.tools.browser_control.search.providers import GOOGLE_PROVIDER, YOUTUBE_PROVIDER
from jarvis_lite.tools.browser_control.search.search_verification import verify_search_navigation


@pytest.mark.unit
def test_verified_destination_and_query_readback() -> None:
    res = verify_search_navigation(
        GOOGLE_PROVIDER,
        "C++ tutorial",
        "https://www.google.com/search?q=C%2B%2B+tutorial&hl=en",
        http_status=200,
    )
    assert res.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED
    assert res.destination_match is True
    assert res.query_match is True
    assert res.observed_query == "C++ tutorial"
    assert res.result_content_verified is False

    res_yt = verify_search_navigation(
        YOUTUBE_PROVIDER,
        "पाइथन कोर्स",
        "https://www.youtube.com/results?search_query=%E0%A4%AA%E0%A4%BE%E0%A4%87%E0%A4%A5%E0%A4%A8+%E0%A4%95%E0%A5%8B%E0%A4%B0%E0%A5%8D%E0%A4%B8",
        http_status=200,
    )
    assert res_yt.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED
    assert res_yt.query_match is True


@pytest.mark.unit
def test_destination_mismatch_and_substring_host_rejected() -> None:
    res = verify_search_navigation(
        GOOGLE_PROVIDER,
        "python",
        "https://evil-google.com/search?q=python",
        http_status=200,
    )
    assert res.outcome == SearchOutcome.SEARCH_DESTINATION_MISMATCH
    assert res.destination_match is False
    assert res.error_code == "SEARCH_DESTINATION_MISMATCH"


@pytest.mark.unit
def test_consent_and_login_destinations_require_user_attention() -> None:
    res = verify_search_navigation(
        GOOGLE_PROVIDER,
        "python",
        "https://consent.google.com/m?continue=https://www.google.com/search?q=python",
        http_status=200,
    )
    assert res.outcome == SearchOutcome.USER_ATTENTION_REQUIRED
    assert res.error_code == "SEARCH_USER_ATTENTION_REQUIRED"


@pytest.mark.unit
def test_query_rewrite_duplicate_params_and_http_429() -> None:
    rewrite = verify_search_navigation(
        GOOGLE_PROVIDER,
        "python",
        "https://www.google.com/search?q=different+query",
        http_status=200,
    )
    assert rewrite.outcome == SearchOutcome.SEARCH_QUERY_MISMATCH
    assert rewrite.observed_query == "different query"

    dup = verify_search_navigation(
        GOOGLE_PROVIDER,
        "python",
        "https://www.google.com/search?q=python&q=other",
        http_status=200,
    )
    assert dup.outcome == SearchOutcome.SEARCH_QUERY_MISMATCH

    r429 = verify_search_navigation(
        GOOGLE_PROVIDER,
        "python",
        "https://www.google.com/search?q=python",
        http_status=429,
    )
    assert r429.outcome == SearchOutcome.HTTP_ERROR
    assert r429.error_code == "SEARCH_RATE_LIMITED"
