"""Recovery policy contract strictly preventing unsafe mutation replay."""

from __future__ import annotations

from jarvis_lite.tools.browser_control.reliability.models import (
    BrowserFailure,
    FailureCategory,
    RecoveryDecision,
    RecoveryDecisionType,
)

_USER_ATTENTION_CODES = frozenset(
    {
        "LOGIN_REQUIRED",
        "CONSENT_REQUIRED",
        "CAPTCHA_OR_CHALLENGE",
        "TLS_ERROR",
        "ACCESS_RESTRICTED",
        "HTTP_UNAUTHORIZED",
    }
)


def evaluate_recovery_policy(
    failure: BrowserFailure,
    *,
    is_read_only_operation: bool,
    remaining_deadline_ms: float | None = None,
    max_read_only_retries: int = 1,
    cancelled: bool = False,
) -> RecoveryDecision:
    """Decide safe next recovery step based on failure category, stage, side effects, and deadline."""
    if cancelled or failure.category == FailureCategory.CANCELLATION:
        return RecoveryDecision(
            decision=RecoveryDecisionType.STOP_CANCELLED,
            eligible=False,
            reason_code="CANCELLED",
            permitted_attempts=0,
            remaining_deadline_ms=remaining_deadline_ms,
            requires_user_authorization=False,
            requires_target_revalidation=False,
            recovery_guidance="Execution was cancelled; issue a fresh user instruction if still needed.",
            mutation_replay_blocked=True,
        )

    if failure.error_code in _USER_ATTENTION_CODES or failure.category == FailureCategory.TLS:
        return RecoveryDecision(
            decision=RecoveryDecisionType.REQUEST_USER_ATTENTION,
            eligible=False,
            reason_code=failure.error_code,
            permitted_attempts=0,
            remaining_deadline_ms=remaining_deadline_ms,
            requires_user_authorization=True,
            requires_target_revalidation=True,
            recovery_guidance="User manual action required in the browser; run 'recheck current page' afterwards.",
            mutation_replay_blocked=True,
        )

    if failure.error_code in {"RATE_LIMITED", "SEARCH_RATE_LIMITED"}:
        return RecoveryDecision(
            decision=RecoveryDecisionType.RETURN_FAILURE,
            eligible=False,
            reason_code="RATE_LIMITED",
            permitted_attempts=0,
            remaining_deadline_ms=remaining_deadline_ms,
            requires_user_authorization=False,
            requires_target_revalidation=False,
            recovery_guidance="Wait before retrying manually; automatic rate-limit retries are forbidden.",
            mutation_replay_blocked=True,
        )

    if failure.category == FailureCategory.BROWSER_LIFECYCLE:
        return RecoveryDecision(
            decision=RecoveryDecisionType.REQUIRE_NEW_SESSION,
            eligible=False,
            reason_code=failure.error_code,
            permitted_attempts=0,
            remaining_deadline_ms=remaining_deadline_ms,
            requires_user_authorization=True,
            requires_target_revalidation=False,
            recovery_guidance="Start a new managed session explicitly or confirm browser restart.",
            mutation_replay_blocked=True,
        )

    if failure.category == FailureCategory.PAGE_LIFECYCLE:
        return RecoveryDecision(
            decision=RecoveryDecisionType.REINSPECT_STATE,
            eligible=True,
            reason_code=failure.error_code,
            permitted_attempts=0,
            remaining_deadline_ms=remaining_deadline_ms,
            requires_user_authorization=False,
            requires_target_revalidation=True,
            recovery_guidance="Re-inspect open managed tabs/page before targeting again.",
            mutation_replay_blocked=True,
        )

    if failure.category == FailureCategory.RESOURCE:
        return RecoveryDecision(
            decision=RecoveryDecisionType.DEFER_RESOURCE_LIMIT,
            eligible=False,
            reason_code=failure.error_code,
            permitted_attempts=0,
            remaining_deadline_ms=remaining_deadline_ms,
            requires_user_authorization=False,
            requires_target_revalidation=False,
            recovery_guidance="Free unused managed tabs or memory before retrying.",
            mutation_replay_blocked=True,
        )

    if failure.partial_state or failure.error_code == "VIDEO_PAGE_OPENED_PLAYBACK_PENDING":
        return RecoveryDecision(
            decision=RecoveryDecisionType.RETURN_PARTIAL_RESULT,
            eligible=False,
            reason_code=failure.error_code,
            permitted_attempts=0,
            remaining_deadline_ms=remaining_deadline_ms,
            requires_user_authorization=False,
            requires_target_revalidation=True,
            recovery_guidance="Earlier step completed; verify current page state rather than replaying mutation.",
            mutation_replay_blocked=True,
        )

    # Strict rule: NEVER auto-replay mutating actions or side-effect-uncertain failures
    if not is_read_only_operation or failure.side_effect_possible:
        return RecoveryDecision(
            decision=RecoveryDecisionType.REQUIRE_NEW_USER_COMMAND if failure.side_effect_possible else RecoveryDecisionType.RETURN_FAILURE,
            eligible=False,
            reason_code=failure.error_code,
            permitted_attempts=0,
            remaining_deadline_ms=remaining_deadline_ms,
            requires_user_authorization=False,
            requires_target_revalidation=failure.side_effect_possible,
            recovery_guidance="Automatic mutation replay is blocked; inspect state or issue a new explicit command.",
            mutation_replay_blocked=True,
        )

    has_budget = remaining_deadline_ms is None or remaining_deadline_ms > 300.0
    if failure.retryable and max_read_only_retries > 0 and has_budget:
        return RecoveryDecision(
            decision=RecoveryDecisionType.RETRY_READ_ONLY,
            eligible=True,
            reason_code=failure.error_code,
            permitted_attempts=max_read_only_retries,
            remaining_deadline_ms=remaining_deadline_ms,
            requires_user_authorization=False,
            requires_target_revalidation=False,
            recovery_guidance="Eligible for bounded read-only retry within remaining deadline.",
            mutation_replay_blocked=True,
        )

    return RecoveryDecision(
        decision=RecoveryDecisionType.RETURN_FAILURE,
        eligible=False,
        reason_code=failure.error_code,
        permitted_attempts=0,
        remaining_deadline_ms=remaining_deadline_ms,
        requires_user_authorization=False,
        requires_target_revalidation=False,
        recovery_guidance="Return classified failure cleanly without background retries.",
        mutation_replay_blocked=True,
    )
