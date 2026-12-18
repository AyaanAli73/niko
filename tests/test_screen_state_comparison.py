"""Tests for Part 8.5 deterministic state comparison & mandatory condition precedence."""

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


def test_stale_and_unknown_never_produce_verified() -> None:
    exp = ExpectedState(
        expectation_id="exp-s",
        request_id="req-s",
        session_id="s1",
        action_id="T001",
        target_identity="apply_btn",
        expectation_kind=ExpectationKind.SAFE_LABEL_CHANGED,
        expected_value="Applied count = 1",
        comparison_operator=ComparisonOperator.EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
    )
    ev_stale = compare_expected_state(
        expectation=exp,
        observed_value="Applied count = 1",
        freshness_status="STALE",
    )
    assert ev_stale.comparison_status == ComparisonStatus.STALE

    ev_unknown = compare_expected_state(expectation=exp, observed_value=None)
    assert ev_unknown.comparison_status == ComparisonStatus.UNKNOWN


def test_optional_match_cannot_override_failed_mandatory_condition() -> None:
    cfg = ConfigurationManager().load().config
    svc = PostActionVerificationService(config=cfg, sleep_fn=lambda _s: None)
    e_mand = ExpectedState(
        expectation_id="exp-mand",
        request_id="r1",
        session_id="s1",
        action_id="T001",
        target_identity="dialog",
        expectation_kind=ExpectationKind.DIALOG_OPENED,
        expected_value=True,
        comparison_operator=ComparisonOperator.BOOLEAN_EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
        mandatory=True,
    )
    e_opt = ExpectedState(
        expectation_id="exp-opt",
        request_id="r1",
        session_id="s1",
        action_id="T001",
        target_identity="label",
        expectation_kind=ExpectationKind.SAFE_LABEL_CHANGED,
        expected_value="ok",
        comparison_operator=ComparisonOperator.EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
        mandatory=False,
    )

    def _probe(e: ExpectedState):
        if e.expectation_id == "exp-opt":
            return compare_expected_state(expectation=e, observed_value="ok")
        return compare_expected_state(expectation=e, observed_value=False)

    res = svc.verify_postconditions(
        request_id="r1",
        action_id="T001",
        expectations=[e_mand, e_opt],
        probe_fn=_probe,
    )
    assert res.status == "PARTIALLY_EXECUTED"
    assert res.dependent_state_established is False
