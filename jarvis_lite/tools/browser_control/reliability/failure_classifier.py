"""Centralized deterministic failure classifier implementing strict Part 3.5 precedence."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.tools.browser_control.reliability.exception_mapper import (
    map_native_browser_exception,
)
from jarvis_lite.tools.browser_control.reliability.http_classifier import classify_http_status
from jarvis_lite.tools.browser_control.reliability.models import (
    BrowserFailure,
    FailureCategory,
    FailureEvidence,
    NetworkObservation,
    OperationStage,
    PageStateClassification,
)

_LOGGER = logging.getLogger("jarvis_lite.browser.reliability")

_MUTATION_STAGES = frozenset(
    {
        OperationStage.MUTATION_SUBMITTED,
        OperationStage.NAVIGATION_OBSERVED,
        OperationStage.RESULT_SELECTED,
        OperationStage.MEDIA_PLAY_REQUESTED,
        OperationStage.VERIFICATION_STARTED,
    }
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sanitize_failure_text(text: str | None) -> str:
    """Strip URL query strings / sensitive credentials from loggable exception text."""
    if not text:
        return ""
    import re

    redacted = re.sub(r"(https?://[^\s/?#]+)(?:[^\s]*)", r"\1/<redacted>", str(text))
    return redacted[:220]


def classify_failure(
    *,
    request_id: str,
    tool_id: str,
    stage: OperationStage,
    exception: BaseException | None = None,
    error_code: str | None = None,
    cancelled: bool = False,
    permission_denied: bool = False,
    resource_error_code: str | None = None,
    dependency_missing: bool = False,
    browser_connected: bool | None = True,
    page_closed: bool | None = False,
    page_changed: bool = False,
    http_status: int | None = None,
    retry_after_header: str | None = None,
    page_state: PageStateClassification | None = None,
    network_observation: NetworkObservation | None = None,
    provider_id: str | None = None,
    navigation_generation: int | None = None,
    partial_state: dict[str, Any] | None = None,
    message_hint: str | None = None,
    log_warning: bool = True,
) -> BrowserFailure:
    """Classify browser & network failures via deterministic precedence while preserving secondary evidence."""
    now = _utc_now_iso()
    side_effect_possible = stage in _MUTATION_STAGES
    evidence: list[FailureEvidence] = []

    if partial_state:
        evidence.append(
            FailureEvidence(
                evidence_type="PARTIAL_STATE",
                source="OPERATION_STAGE",
                observed_at=now,
                operation_stage=stage.value,
                sanitized_details=f"Recorded completed partial keys: {sorted(partial_state.keys())}",
            )
        )

    if network_observation is not None:
        evidence.append(
            FailureEvidence(
                evidence_type="NETWORK_STATE",
                source="NETWORK_INTERFACE_STATE" if not network_observation.probe_executed else "EXPLICIT_CONNECTIVITY_PROBE",
                observed_at=network_observation.observed_at,
                code=network_observation.error_code or network_observation.connectivity_classification.value,
                sanitized_details=f"iface={network_observation.interface_availability}, scope={network_observation.scope}",
            )
        )

    if http_status is not None:
        evidence.append(
            FailureEvidence(
                evidence_type="HTTP_STATUS",
                source="MAIN_NAVIGATION_RESPONSE",
                observed_at=now,
                http_status=http_status,
                sanitized_details=f"main_frame_status={http_status}",
            )
        )

    if page_state is not None:
        evidence.append(
            FailureEvidence(
                evidence_type="PAGE_STATE",
                source="DOM_OBSERVATION",
                observed_at=now,
                page_classification=page_state.value,
                navigation_generation=navigation_generation,
            )
        )

    if exception is not None:
        evidence.append(
            FailureEvidence(
                evidence_type="EXCEPTION",
                source="PLAYWRIGHT_EXCEPTION",
                observed_at=now,
                exception_type=type(exception).__name__,
                browser_connected=browser_connected,
                page_closed=page_closed,
                operation_stage=stage.value,
                sanitized_details=sanitize_failure_text(str(exception)),
            )
        )

    category = FailureCategory.UNKNOWN
    final_code = error_code or "INTERNAL_ERROR"
    confidence = "MEDIUM"
    retryable = False
    requires_user_attention = False
    retry_after_seconds: int | None = None
    recovery_options: tuple[str, ...] = ("check_failure_status",)
    safe_msg = message_hint or "The browser operation did not complete."

    mapped = map_native_browser_exception(exception) if exception is not None else None
    http_cls = classify_http_status(http_status, retry_after_header=retry_after_header)

    # Strict Precedence Order (Section 25):
    # 1. Explicit cancellation
    if cancelled or final_code in {"CANCELLED", "BROWSER_CANCELLED", "MEDIA_OPERATION_CANCELLED", "EMERGENCY_STOPPED"}:
        category = FailureCategory.CANCELLATION
        final_code = "CANCELLED"
        confidence = "HIGH"
        safe_msg = "Operation cancelled before verified completion."
        recovery_options = ("issue_new_command",)
    # 2. Invalid request / Permission denied
    elif permission_denied or final_code in {
        "PERMISSION_DENIED",
        "UNSAFE_OPERATION",
        "RECOVERY_NOT_AUTHORIZED",
        "BROWSER_INVALID_URL",
        "BROWSER_BLOCKED_SCHEME",
        "BROWSER_BLOCKED_TARGET",
        "BROWSER_REDIRECT_BLOCKED",
        "HISTORY_REDIRECT_BLOCKED",
        "INVALID_ARGUMENT",
    }:
        category = (
            FailureCategory.REQUEST_VALIDATION
            if final_code in {"BROWSER_INVALID_URL", "INVALID_ARGUMENT"}
            else FailureCategory.PERMISSION
        )
        confidence = "HIGH"
        safe_msg = message_hint or f"Operation blocked by validation/security policy ({final_code})."
    # 3. Resource admission failure
    elif resource_error_code or final_code in {"RESOURCE_INSUFFICIENT", "TAB_LIMIT_REACHED", "STORAGE_INSUFFICIENT", "EXECUTION_BUSY"}:
        category = FailureCategory.RESOURCE
        final_code = resource_error_code or final_code
        confidence = "HIGH"
        safe_msg = message_hint or "Insufficient system/browser resource budget for requested operation."
        recovery_options = ("close_unused_tabs", "retry_later")
    # 4. Dependency missing
    elif dependency_missing or final_code in {"BROWSER_PLAYWRIGHT_MISSING", "BROWSER_DRIVER_UNAVAILABLE", "BROWSER_NOT_FOUND"}:
        category = FailureCategory.DEPENDENCY
        final_code = final_code if final_code != "INTERNAL_ERROR" else "BROWSER_DRIVER_UNAVAILABLE"
        confidence = "HIGH"
        safe_msg = message_hint or "Required Playwright runtime or compatible browser backend unavailable."
    # 5. Browser disconnected
    elif browser_connected is False or (mapped and mapped.error_code == "BROWSER_DISCONNECTED") or final_code in {"BROWSER_SESSION_DISCONNECTED", "BROWSER_DISCONNECTED", "BROWSER_SESSION_NOT_ACTIVE"}:
        category = FailureCategory.BROWSER_LIFECYCLE
        final_code = "BROWSER_DISCONNECTED"
        confidence = "HIGH"
        safe_msg = "Managed browser session is closed or disconnected."
        recovery_options = ("restart_session_after_confirmation",)
    # 6. Page closed or changed
    elif page_closed or page_changed or (mapped and mapped.error_code == "PAGE_CLOSED") or final_code in {"BROWSER_PAGE_CLOSED", "PAGE_CLOSED", "PAGE_TARGET_CHANGED", "TAB_STATE_STALE", "MEDIA_TARGET_STALE", "RESULT_STALE"}:
        category = FailureCategory.PAGE_LIFECYCLE
        if page_closed or final_code in {"BROWSER_PAGE_CLOSED", "PAGE_CLOSED"}:
            final_code = "PAGE_CLOSED"
        elif final_code not in {"TAB_STATE_STALE", "MEDIA_TARGET_STALE", "RESULT_STALE"}:
            final_code = "PAGE_TARGET_CHANGED"
        confidence = "HIGH"
        safe_msg = message_hint or "Target browser page closed or navigated to a new state."
        recovery_options = ("reinspect_current_page",)
    # 7. TLS / security error
    elif (
        (mapped and mapped.error_code == "TLS_ERROR")
        or page_state == PageStateClassification.BROWSER_SECURITY_WARNING
        or final_code == "TLS_ERROR"
    ):
        category = FailureCategory.TLS
        final_code = "TLS_ERROR"
        confidence = "HIGH"
        requires_user_attention = True
        safe_msg = "Secure TLS certificate check failed; automatic navigation halted safely."
        recovery_options = ("manual_inspection",)
    # 8. Access restriction (Login / Consent / CAPTCHA / Blocked / 429)
    elif page_state in {
        PageStateClassification.LOGIN_REQUIRED,
        PageStateClassification.CONSENT_REQUIRED,
        PageStateClassification.CAPTCHA_OR_CHALLENGE,
        PageStateClassification.RATE_LIMITED,
        PageStateClassification.ACCESS_FORBIDDEN,
        PageStateClassification.CONTENT_UNAVAILABLE,
    } or final_code in {
        "LOGIN_REQUIRED",
        "CONSENT_REQUIRED",
        "CAPTCHA_OR_CHALLENGE",
        "RATE_LIMITED",
        "SEARCH_RATE_LIMITED",
        "SEARCH_USER_ATTENTION_REQUIRED",
        "ACCESS_RESTRICTED",
        "CONTENT_UNAVAILABLE",
    }:
        category = FailureCategory.ACCESS_RESTRICTION
        requires_user_attention = True
        if page_state == PageStateClassification.LOGIN_REQUIRED or final_code == "LOGIN_REQUIRED":
            final_code = "LOGIN_REQUIRED"
            safe_msg = "Website requires manual user login; automatic interaction paused."
        elif page_state == PageStateClassification.CONSENT_REQUIRED or final_code == "CONSENT_REQUIRED":
            final_code = "CONSENT_REQUIRED"
            safe_msg = "Website displays a consent prompt requiring manual user decision."
        elif page_state == PageStateClassification.CAPTCHA_OR_CHALLENGE or final_code == "CAPTCHA_OR_CHALLENGE":
            final_code = "CAPTCHA_OR_CHALLENGE"
            safe_msg = "Website verification/CAPTCHA challenge requires manual user completion."
        elif page_state == PageStateClassification.RATE_LIMITED or final_code in {"RATE_LIMITED", "SEARCH_RATE_LIMITED"}:
            final_code = "RATE_LIMITED"
            retry_after_seconds = http_cls.retry_after_seconds if http_cls else None
            safe_msg = "Website temporarily rate-limited requests; automatic retries stopped."
        elif page_state == PageStateClassification.CONTENT_UNAVAILABLE or final_code == "CONTENT_UNAVAILABLE":
            final_code = "CONTENT_UNAVAILABLE"
            requires_user_attention = False
            safe_msg = message_hint or "Requested page or media content is unavailable."
        else:
            final_code = "ACCESS_RESTRICTED"
            safe_msg = message_hint or "Website restricted automated access to this page."
        recovery_options = ("manual_handover", "reinspect_after_user_action")
    # 9. Specific DNS / Transport / Network offline classification
    elif (mapped and mapped.category in {FailureCategory.DNS, FailureCategory.TRANSPORT, FailureCategory.NETWORK}) or (
        network_observation is not None
        and not network_observation.has_non_loopback
        and (mapped is not None or final_code in {"BROWSER_NAVIGATION_FAILED", "INTERNET_UNAVAILABLE_LIKELY"})
    ) or final_code in {
        "DNS_ERROR",
        "CONNECTION_REFUSED",
        "CONNECTION_RESET",
        "PROXY_CONNECTION_FAILED",
        "CONNECTION_TIMEOUT",
        "DESTINATION_UNREACHABLE",
        "INTERNET_UNAVAILABLE_LIKELY",
        "INTERNET_UNAVAILABLE",
    }:
        if mapped and mapped.category == FailureCategory.DNS or final_code == "DNS_ERROR":
            category = FailureCategory.DNS
            final_code = "DNS_ERROR"
            safe_msg = message_hint or "Website domain could not be resolved via DNS."
        elif mapped and mapped.category == FailureCategory.TRANSPORT or final_code in {
            "CONNECTION_REFUSED",
            "CONNECTION_RESET",
            "PROXY_CONNECTION_FAILED",
            "CONNECTION_TIMEOUT",
        }:
            category = FailureCategory.TRANSPORT
            final_code = mapped.error_code if mapped else final_code
            safe_msg = mapped.summary if mapped else (message_hint or "Transport connection failed.")
        elif network_observation is not None and not network_observation.has_non_loopback:
            category = FailureCategory.NETWORK
            final_code = "INTERNET_UNAVAILABLE_LIKELY"
            confidence = "HIGH"
            safe_msg = "No active external network interface detected; online request could not complete."
        else:
            category = FailureCategory.NETWORK
            final_code = mapped.error_code if mapped else final_code
            safe_msg = message_hint or "Destination host could not be reached over the network."
        retryable = bool(mapped.retryable_read_only if mapped else False)
        recovery_options = ("check_network_status", "authorized_network_diagnose")
    # 10. HTTP Errors
    elif http_cls is not None and http_cls.category is not None:
        category = http_cls.category
        final_code = http_cls.error_code or "BROWSER_HTTP_ERROR"
        confidence = "HIGH"
        retryable = http_cls.retryable_read_only
        requires_user_attention = http_cls.requires_user_attention
        retry_after_seconds = http_cls.retry_after_seconds
        safe_msg = http_cls.summary
    # 11. Timeouts
    elif (mapped and mapped.category == FailureCategory.TIMEOUT) or final_code in {"BROWSER_NAVIGATION_TIMEOUT", "BROWSER_LAUNCH_TIMEOUT", "SEARCH_TIMEOUT", "TIMEOUT", "MEDIA_TIMEOUT"}:
        category = FailureCategory.TIMEOUT
        final_code = "TIMEOUT"
        confidence = "HIGH"
        retryable = not side_effect_possible
        if network_observation is not None and not network_observation.has_non_loopback:
            safe_msg = "Operation timed out and no active network interface is currently up."
        else:
            safe_msg = message_hint or "Destination did not respond within the allowed timeout."
    # 12. Unsupported layout vs empty results
    elif page_state in {PageStateClassification.LAYOUT_UNRECOGNIZED, PageStateClassification.EMPTY_RESULTS_CONFIRMED} or final_code in {
        "DOM_LAYOUT_UNRECOGNIZED",
        "EMPTY_RESULTS_CONFIRMED",
        "NO_ELIGIBLE_RESULTS",
        "RESULT_AMBIGUOUS",
    }:
        if page_state == PageStateClassification.LAYOUT_UNRECOGNIZED or final_code == "DOM_LAYOUT_UNRECOGNIZED":
            category = FailureCategory.PAGE_LAYOUT
            final_code = "DOM_LAYOUT_UNRECOGNIZED"
            safe_msg = "Page layout did not match supported selectors; no arbitrary click was attempted."
        else:
            category = FailureCategory.RESULT_SELECTION
            if page_state == PageStateClassification.EMPTY_RESULTS_CONFIRMED:
                final_code = "EMPTY_RESULTS_CONFIRMED"
            safe_msg = message_hint or "No unambiguous eligible result matched the request."
        confidence = "HIGH"
    # 13. Media / verification failures
    elif final_code in {"VIDEO_PAGE_OPENED_PLAYBACK_PENDING", "MEDIA_PROGRESS_NOT_VERIFIED", "MEDIA_AD_PLAYING_WAIT", "MEDIA_PLAY_FAILED", "MEDIA_PLAYER_NOT_FOUND"}:
        category = FailureCategory.MEDIA
        if partial_state and partial_state.get("video_page_opened"):
            final_code = "VIDEO_PAGE_OPENED_PLAYBACK_PENDING"
            side_effect_possible = True
            safe_msg = "Selected video page opened, but playback progress could not be verified."
        else:
            safe_msg = message_hint or "Browser media operation could not verify playback."
    elif final_code in {"SEARCH_DESTINATION_MISMATCH", "SEARCH_QUERY_MISMATCH", "VERIFICATION_FAILED"}:
        category = FailureCategory.VERIFICATION
        safe_msg = message_hint or "Destination or state verification did not match the expected target."
    elif mapped is not None:
        category = mapped.category
        final_code = mapped.error_code
        safe_msg = mapped.summary

    failure = BrowserFailure(
        failure_id=f"bfail_{uuid.uuid4().hex[:10]}",
        request_id=request_id,
        tool_id=tool_id,
        category=category,
        error_code=final_code,
        operation_stage=stage,
        confidence=confidence,
        evidence=tuple(evidence),
        retryable=retryable,
        requires_user_attention=requires_user_attention,
        side_effect_possible=side_effect_possible,
        recovery_options=recovery_options,
        safe_message=safe_msg,
        observed_at=now,
        http_status=http_status,
        retry_after_seconds=retry_after_seconds,
        partial_state=dict(partial_state or {}),
    )
    if log_warning:
        _LOGGER.warning(
            "tool=%s category=%s error_code=%s stage=%s provider=%s http=%s side_effect_possible=%s",
            tool_id,
            category.value,
            final_code,
            stage.value,
            provider_id or "none",
            http_status if http_status is not None else "none",
            side_effect_possible,
        )
    return failure
