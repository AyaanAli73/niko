"""Tests for Part 8.5 bounded delayed transitions, unexpected transitions, & timeouts."""

from __future__ import annotations

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.verification import (
    ComparisonOperator,
    ExpectationKind,
    ExpectedState,
    PostActionVerificationService,
    compare_expected_state,
)


def test_delayed_transition_succeeds_without_repeating_mutation() -> None:
    cfg = ConfigurationManager().load().config
    svc = PostActionVerificationService(config=cfg, sleep_fn=lambda _s: None)
    exp = ExpectedState(
        expectation_id="exp-delay",
        request_id="r1",
        session_id="s1",
        action_id="T001",
        target_identity="status",
        expectation_kind=ExpectationKind.SAFE_LABEL_CHANGED,
        expected_value="Applied count = 1",
        comparison_operator=ComparisonOperator.EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
    )
    calls = [0]

    def _probe(e: ExpectedState):
        calls[0] += 1
        return compare_expected_state(
            expectation=e,
            observed_value="Applied count = 1" if calls[0] >= 3 else "Applied count = 0",
        )

    res = svc.verify_postconditions(request_id="r1", action_id="T001", expectations=[exp], probe_fn=_probe)
    assert res.status == "VERIFIED"
    assert res.observation_attempts == 3


def test_unexpected_dialog_stops_verification_with_manual_takeover() -> None:
    cfg = ConfigurationManager().load().config
    svc = PostActionVerificationService(config=cfg, sleep_fn=lambda _s: None)
    exp = ExpectedState(
        expectation_id="exp-unexp",
        request_id="r1",
        session_id="s1",
        action_id="T001",
        target_identity="status",
        expectation_kind=ExpectationKind.SAFE_LABEL_CHANGED,
        expected_value="Done",
        comparison_operator=ComparisonOperator.EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
    )
    res = svc.verify_postconditions(
        request_id="r1",
        action_id="T001",
        expectations=[exp],
        probe_fn=lambda e: compare_expected_state(expectation=e, observed_value="Pending"),
        unexpected_transition_fn=lambda: "Unexpected modal dialog opened.",
    )
    assert res.status == "TARGET_CHANGED"
    assert res.manual_takeover_required is True
    assert res.dependent_state_established is False
