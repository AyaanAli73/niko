"""Tests for Part 8.5 accessible control-state verification (checkbox, removal, label)."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.vision.verification import (
    ComparisonOperator,
    ComparisonStatus,
    ExpectationKind,
    ExpectedState,
    verify_control_state,
)


@dataclass
class _StubEl:
    checked: bool = True
    selected: bool = False
    safe_name: str = "Applied count = 1"


def test_checkbox_and_removal_verification() -> None:
    exp_chk = ExpectedState(
        expectation_id="exp-chk",
        request_id="r1",
        session_id="s1",
        action_id="T001",
        target_identity="chk-1",
        expectation_kind=ExpectationKind.CONTROL_CHECKED,
        expected_value=True,
        comparison_operator=ComparisonOperator.BOOLEAN_EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
    )
    ev = verify_control_state(expectation=exp_chk, element=_StubEl(checked=True))
    assert ev.comparison_status == ComparisonStatus.MATCH

    exp_rem = ExpectedState(
        expectation_id="exp-rem",
        request_id="r1",
        session_id="s1",
        action_id="T002",
        target_identity="btn-1",
        expectation_kind=ExpectationKind.CONTROL_REMOVED,
        expected_value=False,
        comparison_operator=ComparisonOperator.ABSENT,
        approved_observation_scope="native_fixture",
        required_backend="uia",
    )
    ev_rem = verify_control_state(expectation=exp_rem, element=None)
    assert ev_rem.comparison_status == ComparisonStatus.MATCH
