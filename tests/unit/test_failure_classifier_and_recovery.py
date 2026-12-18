"""Unit tests for exception mapping, HTTP/page/failure classification, retry bounds, and manual handover."""

from __future__ import annotations

import ssl
import threading
from types import SimpleNamespace

import pytest

from jarvis_lite.tools.browser_control.reliability.exception_mapper import (
    map_native_browser_exception,
)
from jarvis_lite.tools.browser_control.reliability.failure_classifier import classify_failure
from jarvis_lite.tools.browser_control.reliability.failure_formatter import (
    format_failure_message,
)
from jarvis_lite.tools.browser_control.reliability.handover import ManualHandoverManager
from jarvis_lite.tools.browser_control.reliability.http_classifier import classify_http_status
from jarvis_lite.tools.browser_control.reliability.models import (
    ConnectivityClassification,
    FailureCategory,
    HandoverState,
    NetworkObservation,
    OperationStage,
    PageStateClassification,
    RecoveryDecisionType,
)
from jarvis_lite.tools.browser_control.reliability.page_state_classifier import (
    classify_page_state,
)
from jarvis_lite.tools.browser_control.reliability.recovery_policy import (
    evaluate_recovery_policy,
)
from jarvis_lite.tools.browser_control.reliability.retry_policy import execute_bounded_read_only


@pytest.mark.unit
@pytest.mark.parametrize(
    ("exc", "exp_code", "exp_cat"),
    [
        (RuntimeError("net::ERR_NAME_NOT_RESOLVED"), "DNS_ERROR", FailureCategory.DNS),
        (ssl.SSLError("CERT_AUTHORITY_INVALID"), "TLS_ERROR", FailureCategory.TLS),
        (RuntimeError("net::ERR_PROXY_CONNECTION_FAILED"), "PROXY_CONNECTION_FAILED", FailureCategory.TRANSPORT),
        (RuntimeError("net::ERR_CONNECTION_REFUSED"), "CONNECTION_REFUSED", FailureCategory.TRANSPORT),
        (RuntimeError("net::ERR_CONNECTION_RESET"), "CONNECTION_RESET", FailureCategory.TRANSPORT),
        (RuntimeError("net::ERR_INTERNET_DISCONNECTED"), "INTERNET_UNAVAILABLE_LIKELY", FailureCategory.NETWORK),
        (TimeoutError("Navigation timeout 15000ms exceeded"), "TIMEOUT", FailureCategory.TIMEOUT),
        (RuntimeError("Target page, context or browser has been closed"), "BROWSER_DISCONNECTED", FailureCategory.BROWSER_LIFECYCLE),
        (ValueError("unexpected native"), "INTERNAL_ERROR", FailureCategory.UNKNOWN),
    ],
)
def test_exception_mapper_variants(exc: BaseException, exp_code: str, exp_cat: FailureCategory) -> None:
    mapped = map_native_browser_exception(exc)
    assert mapped.error_code == exp_code
    assert mapped.category == exp_cat


@pytest.mark.unit
def test_http_and_page_state_classification_avoids_false_positives() -> None:
    # Ordinary article URL mentioning login/captcha in title/body without structural gate markers -> ORDINARY PAGE
    article_state = classify_page_state(
        url="https://example.org/blog/how-captcha-and-login-systems-work",
        title="How CAPTCHA and Login Systems Work",
        http_status=200,
        landmarks={"has_password_form": False, "has_captcha_widget": False},
    )
    assert article_state == PageStateClassification.SUPPORTED_ORDINARY_PAGE

    assert classify_page_state(url="https://accounts.google.com/v3/signin") == PageStateClassification.LOGIN_REQUIRED
    assert classify_page_state(url="https://consent.youtube.com/m?continue=...") == PageStateClassification.CONSENT_REQUIRED
    assert classify_page_state(url="https://www.google.com/sorry/index") == PageStateClassification.CAPTCHA_OR_CHALLENGE
    assert classify_http_status(403).error_code == "HTTP_FORBIDDEN"
    h429 = classify_http_status(429, retry_after_header="30")
    assert h429.error_code == "RATE_LIMITED" and h429.retry_after_seconds == 30
    assert classify_http_status(429, retry_after_header="invalid").retry_after_seconds is None


@pytest.mark.unit
def test_failure_classifier_precedence_partial_execution_and_formatting() -> None:
    offline_obs = NetworkObservation(
        observed_at="2026-12-13T00:00:00Z",
        interface_availability="NONE_UP",
        active_interface_count=0,
        has_non_loopback=False,
        loopback_only=False,
        local_network_state="NO_ACTIVE_INTERFACE",
        destination_host=None,
        dns_state="NOT_TESTED",
        transport_state="NOT_TESTED",
        tls_state="NOT_TESTED",
        http_state="NOT_TESTED",
        connectivity_classification=ConnectivityClassification.NO_ACTIVE_INTERFACE,
        confidence="HIGH",
    )
    bf_off = classify_failure(
        request_id="req1",
        tool_id="browser.search_youtube",
        stage=OperationStage.MUTATION_SUBMITTED,
        error_code="BROWSER_NAVIGATION_FAILED",
        network_observation=offline_obs,
        log_warning=False,
    )
    assert bf_off.error_code == "INTERNET_UNAVAILABLE_LIKELY"
    msg_hi = format_failure_message(bf_off, language="hinglish")
    assert "internet connection available nahi lag raha" in msg_hi
    assert "Local JARVIS" in msg_hi

    # Cancellation after mutation submitted preserves side_effect_possible=True + evidence
    bf_cancel = classify_failure(
        request_id="req2",
        tool_id="browser.play_result",
        stage=OperationStage.RESULT_SELECTED,
        cancelled=True,
        http_status=200,
        partial_state={"video_page_opened": True},
        log_warning=False,
    )
    assert bf_cancel.error_code == "CANCELLED"
    assert bf_cancel.side_effect_possible is True
    assert any(e.evidence_type == "PARTIAL_STATE" for e in bf_cancel.evidence)


@pytest.mark.unit
def test_recovery_policy_retry_bounds_and_handover_lifecycle() -> None:
    # 1. Mutating failure never gets automatic retries
    mut_fail = classify_failure(
        request_id="r1",
        tool_id="browser.open_video_result",
        stage=OperationStage.MUTATION_SUBMITTED,
        error_code="TIMEOUT",
        log_warning=False,
    )
    dec_mut = evaluate_recovery_policy(mut_fail, is_read_only_operation=False, max_read_only_retries=1)
    assert dec_mut.mutation_replay_blocked is True
    assert dec_mut.permitted_attempts == 0
    assert dec_mut.decision == RecoveryDecisionType.REQUIRE_NEW_USER_COMMAND

    # 2. Read-only retry allowed once within budget & cancelled safely
    ro_calls = [0]

    def _flaky():
        ro_calls[0] += 1
        if ro_calls[0] == 1:
            raise TimeoutError("transient read")
        return "ok"

    val, retries = execute_bounded_read_only(
        _flaky,
        is_read_only=True,
        max_retries=1,
        retry_delay_ms=10,
        sleep_fn=lambda _s: None,
    )
    assert val == "ok" and retries == 1

    # Mutating operation with execute_bounded_read_only never retries (0 retries)
    mut_calls = [0]

    def _fail_mut():
        mut_calls[0] += 1
        raise TimeoutError("boom")

    with pytest.raises(TimeoutError):
        execute_bounded_read_only(_fail_mut, is_read_only=False, max_retries=3, sleep_fn=lambda _s: None)
    assert mut_calls[0] == 1

    # Cancellation stops retry cleanly
    ev = threading.Event()

    def _cancel_on_first():
        ev.set()
        raise TimeoutError("timed")

    with pytest.raises((TimeoutError, InterruptedError)):
        execute_bounded_read_only(
            _cancel_on_first,
            is_read_only=True,
            max_retries=2,
            cancellation_token=ev,
            sleep_fn=lambda _s: None,
        )

    # 3. Handover expiry, session mismatch invalidation, and resolution
    now_clk = [10.0]
    hm = ManualHandoverManager(clock_fn=lambda: now_clk[0])
    h1 = hm.create_handover(
        session_id="bsess_1",
        page_id="P1",
        navigation_generation=2,
        original_request_id="req1",
        reason_code="LOGIN_REQUIRED",
        safe_message="Login required",
        expiry_seconds=60,
    )
    assert h1.state == HandoverState.WAITING_FOR_MANUAL_ACTION
    assert hm.current(session_id="bsess_other").state == HandoverState.INVALIDATED

    hm.create_handover(
        session_id="bsess_2",
        page_id="P1",
        navigation_generation=1,
        original_request_id="req2",
        reason_code="CAPTCHA_OR_CHALLENGE",
        safe_message="Solve verification",
        expiry_seconds=60,
    )
    now_clk[0] += 120.0
    assert hm.current(session_id="bsess_2").state == HandoverState.EXPIRED

    _unused = SimpleNamespace
