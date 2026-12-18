"""Tests for Part 8.5 strict browser URL, origin, and document-identity verification."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.vision.models import ObservationStatus
from jarvis_lite.vision.verification import (
    ComparisonOperator,
    ComparisonStatus,
    ExpectationKind,
    ExpectedState,
    UrlComparisonMode,
    strict_url_matches,
    verify_browser_state,
)


@dataclass
class _StubBrowserObs:
    observation_id: str = "bobs-1"
    status: ObservationStatus = ObservationStatus.OBSERVED
    page_id: str = "page-1"
    sanitized_url: str = "http://127.0.0.1:8080/secondary.html"
    document_identity: str = "doc-gen-2"


def test_strict_url_rejects_malicious_substring_domain() -> None:
    assert strict_url_matches(
        "https://example.com/login",
        "https://example.com/login/",
        UrlComparisonMode.APPROVED_ORIGIN_AND_PATH,
    )
    assert not strict_url_matches(
        "https://example.com/login",
        "https://evil-example.com/login",
        UrlComparisonMode.APPROVED_ORIGIN_AND_PATH,
    )


def test_browser_state_verification_checks_page_id_and_url() -> None:
    exp = ExpectedState(
        expectation_id="exp-url",
        request_id="r1",
        session_id="s1",
        action_id="T001",
        target_identity="page-1",
        expectation_kind=ExpectationKind.PAGE_URL_MATCHES,
        expected_value="http://127.0.0.1:8080/secondary.html",
        comparison_operator=ComparisonOperator.APPROVED_URL_MATCH,
        approved_observation_scope="managed_browser",
        required_backend="browser_dom",
    )
    ev_ok = verify_browser_state(
        expectation=exp,
        browser_observation=_StubBrowserObs(),
        expected_page_id="page-1",
    )
    assert ev_ok.comparison_status == ComparisonStatus.MATCH

    ev_wrong_page = verify_browser_state(
        expectation=exp,
        browser_observation=_StubBrowserObs(page_id="page-99"),
        expected_page_id="page-1",
    )
    assert ev_wrong_page.identity_status == "MISMATCH"
    assert ev_wrong_page.comparison_status == ComparisonStatus.MISMATCH
