"""Tests for Part 8.5 ExpectedState contracts and ALREADY_IN_REQUESTED_STATE."""

from __future__ import annotations

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.verification import (
    ComparisonOperator,
    ComparisonStatus,
    ExpectationKind,
    ExpectedState,
    PostActionVerificationService,
    compare_expected_state,
)


def test_already_satisfied_state_skips_redundant_mutation() -> None:
    cfg = ConfigurationManager().load().config
    svc = PostActionVerificationService(config=cfg, sleep_fn=lambda _s: None)
    exp = ExpectedState(
        expectation_id="exp-1",
        request_id="req-1",
        session_id="s1",
        action_id="T001",
        target_identity="chk_enable",
        expectation_kind=ExpectationKind.CONTROL_CHECKED,
        expected_value=True,
        comparison_operator=ComparisonOperator.BOOLEAN_EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
    )
    res = svc.check_already_satisfied(
        request_id="req-1",
        action_id="T001",
        expectations=[exp],
        probe_fn=lambda e: compare_expected_state(expectation=e, observed_value=True, observation_id="obs-0"),
    )
    assert res is not None
    assert res.status == "ALREADY_IN_REQUESTED_STATE"
    assert res.side_effect_possible is False
    assert res.dependent_state_established is True


def test_invalid_boolean_operator_returns_unsupported() -> None:
    exp = ExpectedState(
        expectation_id="exp-2",
        request_id="req-2",
        session_id="s1",
        action_id="T002",
        target_identity="chk",
        expectation_kind=ExpectationKind.CONTROL_CHECKED,
        expected_value=True,
        comparison_operator=ComparisonOperator.BOOLEAN_EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
    )
    ev = compare_expected_state(expectation=exp, observed_value="yes")
    assert ev.comparison_status == ComparisonStatus.UNSUPPORTED
