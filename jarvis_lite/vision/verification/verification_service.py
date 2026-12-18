"""Bounded post-action observation refresh, polling & verification service (Part 8.5)."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.verification.models import (
    ComparisonStatus,
    ExpectedState,
    VerificationEvidenceRecord,
    VerificationResult,
)
from jarvis_lite.vision.verification.state_comparator import compare_expected_state


class PostActionVerificationService:
    """Evaluates pre-action baseline & bounded read-only post-action observation polling."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._sleep = sleep_fn
        self._clock = clock_fn

    def check_already_satisfied(
        self,
        *,
        request_id: str,
        action_id: str,
        expectations: list[ExpectedState],
        probe_fn: Callable[[ExpectedState], VerificationEvidenceRecord],
    ) -> VerificationResult | None:
        """Return ALREADY_IN_REQUESTED_STATE if all mandatory expectations already match pre-action."""
        if not expectations:
            return None
        evidences = [probe_fn(exp) for exp in expectations]
        mandatory_ids = {e.expectation_id for e in expectations if e.mandatory}
        satisfied = [ev.expectation_id for ev in evidences if ev.comparison_status == ComparisonStatus.MATCH]
        if mandatory_ids and mandatory_ids.issubset(set(satisfied)):
            return VerificationResult(
                request_id=request_id,
                action_id=action_id,
                status="ALREADY_IN_REQUESTED_STATE",
                expected_postconditions=tuple(e.expectation_id for e in expectations),
                satisfied_postconditions=tuple(satisfied),
                evidence=tuple(evidences),
                observation_attempts=1,
                elapsed_ms=0.0,
                side_effect_possible=False,
                dependent_state_established=True,
            )
        return None

    def verify_postconditions(
        self,
        *,
        request_id: str,
        action_id: str,
        expectations: list[ExpectedState],
        probe_fn: Callable[[ExpectedState], VerificationEvidenceRecord],
        unexpected_transition_fn: Callable[[], str | None] | None = None,
        cancel_event: threading.Event | None = None,
        side_effect_possible: bool = True,
    ) -> VerificationResult:
        """Poll read-only observations within bounded deadline without ever retrying mutations."""
        start = self._clock()
        v_cfg = self._config.screen.verification
        timeout_s = min(
            float(v_cfg.verification_timeout_seconds),
            float(v_cfg.maximum_verification_timeout_seconds),
        )
        deadline = start + max(0.2, timeout_s)
        max_attempts = max(1, int(v_cfg.maximum_observation_attempts))
        poll_s = max(0.01, float(v_cfg.initial_poll_interval_ms) / 1000.0)
        max_poll_s = max(poll_s, float(v_cfg.maximum_poll_interval_ms) / 1000.0)

        if not expectations:
            return VerificationResult(
                request_id=request_id,
                action_id=action_id,
                status="UNVERIFIED",
                observation_attempts=0,
                elapsed_ms=0.0,
                side_effect_possible=side_effect_possible,
                dependent_state_established=False,
                error_code="UNVERIFIED",
                error_message="No expected postconditions were defined.",
            )

        attempts = 0
        latest_evidence: list[VerificationEvidenceRecord] = []

        while attempts < max_attempts:
            if cancel_event is not None and cancel_event.is_set():
                return VerificationResult(
                    request_id=request_id,
                    action_id=action_id,
                    status="CANCELLED",
                    expected_postconditions=tuple(e.expectation_id for e in expectations),
                    evidence=tuple(latest_evidence),
                    observation_attempts=attempts,
                    elapsed_ms=round((self._clock() - start) * 1000.0, 2),
                    side_effect_possible=side_effect_possible,
                    dependent_state_established=False,
                    error_code="CANCELLED",
                    error_message="Verification cancelled; side-effect uncertainty preserved.",
                )

            if unexpected_transition_fn is not None:
                unexpected = unexpected_transition_fn()
                if unexpected and v_cfg.stop_on_unexpected_transition:
                    return VerificationResult(
                        request_id=request_id,
                        action_id=action_id,
                        status="TARGET_CHANGED",
                        expected_postconditions=tuple(e.expectation_id for e in expectations),
                        evidence=tuple(latest_evidence),
                        observation_attempts=attempts,
                        elapsed_ms=round((self._clock() - start) * 1000.0, 2),
                        side_effect_possible=side_effect_possible,
                        dependent_state_established=False,
                        manual_takeover_required=True,
                        error_code="TARGET_CHANGED",
                        error_message=unexpected,
                    )

            attempts += 1
            latest_evidence = [probe_fn(exp) for exp in expectations]
            ev_by_id = {ev.expectation_id: ev for ev in latest_evidence}

            mandatory = [e for e in expectations if e.mandatory]
            sat = [ev.expectation_id for ev in latest_evidence if ev.comparison_status == ComparisonStatus.MATCH]
            unsat = [
                ev.expectation_id
                for ev in latest_evidence
                if ev.comparison_status in {ComparisonStatus.MISMATCH, ComparisonStatus.STALE, ComparisonStatus.OUT_OF_SCOPE}
            ]
            unk = [
                ev.expectation_id
                for ev in latest_evidence
                if ev.comparison_status in {ComparisonStatus.UNKNOWN, ComparisonStatus.UNSUPPORTED}
            ]

            all_mandatory_matched = all(
                ev_by_id[e.expectation_id].comparison_status == ComparisonStatus.MATCH for e in mandatory
            )
            if all_mandatory_matched and mandatory:
                return VerificationResult(
                    request_id=request_id,
                    action_id=action_id,
                    status="VERIFIED",
                    expected_postconditions=tuple(e.expectation_id for e in expectations),
                    satisfied_postconditions=tuple(sat),
                    unsatisfied_postconditions=tuple(unsat),
                    unknown_postconditions=tuple(unk),
                    evidence=tuple(latest_evidence),
                    observation_attempts=attempts,
                    elapsed_ms=round((self._clock() - start) * 1000.0, 2),
                    side_effect_possible=side_effect_possible,
                    dependent_state_established=True,
                )

            now = self._clock()
            if now >= deadline or attempts >= max_attempts:
                break
            self._sleep(min(poll_s, max(0.0, deadline - now)))
            poll_s = min(max_poll_s, poll_s * 1.5)

        sat = [ev.expectation_id for ev in latest_evidence if ev.comparison_status == ComparisonStatus.MATCH]
        unsat = [
            ev.expectation_id
            for ev in latest_evidence
            if ev.comparison_status in {ComparisonStatus.MISMATCH, ComparisonStatus.STALE, ComparisonStatus.OUT_OF_SCOPE}
        ]
        unk = [
            ev.expectation_id
            for ev in latest_evidence
            if ev.comparison_status in {ComparisonStatus.UNKNOWN, ComparisonStatus.UNSUPPORTED}
        ]
        final_status = "PARTIALLY_EXECUTED" if (sat and (unsat or unk)) else ("TIMEOUT" if self._clock() >= deadline and not sat else "UNVERIFIED")
        return VerificationResult(
            request_id=request_id,
            action_id=action_id,
            status=final_status,
            expected_postconditions=tuple(e.expectation_id for e in expectations),
            satisfied_postconditions=tuple(sat),
            unsatisfied_postconditions=tuple(unsat),
            unknown_postconditions=tuple(unk),
            evidence=tuple(latest_evidence),
            observation_attempts=attempts,
            elapsed_ms=round((self._clock() - start) * 1000.0, 2),
            side_effect_possible=side_effect_possible,
            dependent_state_established=False,
            error_code=final_status,
            error_message="Expected postcondition could not be verified within verification budget.",
        )


def build_receipt_expectation(
    *,
    request_id: str,
    session_id: str,
    action_id: str,
    target_identity: str,
    expectation_kind: Any,
    expected_value: Any,
    operator: Any,
    backend: str = "uia",
    scope: str = "approved_window",
) -> ExpectedState:
    return ExpectedState(
        expectation_id=f"exp-{action_id}",
        request_id=request_id,
        session_id=session_id,
        action_id=action_id,
        target_identity=target_identity,
        expectation_kind=expectation_kind,
        expected_value=expected_value,
        comparison_operator=operator,
        approved_observation_scope=scope,
        required_backend=backend,
    )


__all__ = [
    "PostActionVerificationService",
    "build_receipt_expectation",
    "compare_expected_state",
]
