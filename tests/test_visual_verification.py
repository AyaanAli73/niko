"""Tests for Part 8.5 OCR-assisted verification and out-of-scope privacy guards."""

from __future__ import annotations

from jarvis_lite.vision.verification import (
    ComparisonOperator,
    ComparisonStatus,
    ExpectationKind,
    ExpectedState,
    compare_expected_state,
)


def test_ocr_verification_out_of_scope_without_authorization() -> None:
    exp = ExpectedState(
        expectation_id="exp-ocr",
        request_id="r1",
        session_id="s1",
        action_id="T001",
        target_identity="ocr-region",
        expectation_kind=ExpectationKind.APPROVED_TEXT_VISIBLE,
        expected_value="Saved",
        comparison_operator=ComparisonOperator.EQUALS,
        approved_observation_scope="approved_region",
        required_backend="ocr",
    )
    ev = compare_expected_state(
        expectation=exp,
        observed_value="Saved",
        privacy_status="OUT_OF_SCOPE",
    )
    assert ev.comparison_status == ComparisonStatus.OUT_OF_SCOPE
    assert ev.observed_value is None
