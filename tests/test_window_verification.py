"""Tests for Part 8.5 native window identity and close verification."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.vision.verification import (
    ComparisonOperator,
    ComparisonStatus,
    ExpectationKind,
    ExpectedState,
    verify_window_state,
)


@dataclass
class _StubWin:
    found: bool = True
    hwnd: int = 101
    pid: int = 202
    process_creation_time: str = "t0"
    is_foreground: bool = True
    window_state: str = "NORMAL"


def test_reused_hwnd_with_different_creation_time_rejected() -> None:
    exp = ExpectedState(
        expectation_id="exp-win",
        request_id="r1",
        session_id="s1",
        action_id="T001",
        target_identity="win-101",
        expectation_kind=ExpectationKind.WINDOW_FOREGROUND,
        expected_value=True,
        comparison_operator=ComparisonOperator.BOOLEAN_EQUALS,
        approved_observation_scope="win",
        required_backend="window",
    )
    # Reused HWND with different process creation time
    ev = verify_window_state(
        expectation=exp,
        window_info=_StubWin(hwnd=101, pid=202, process_creation_time="t1"),
        expected_hwnd=101,
        expected_pid=202,
        expected_creation_time="t0",
    )
    assert ev.identity_status == "MISMATCH"
    assert ev.comparison_status == ComparisonStatus.MISMATCH

    # Valid closed window verification
    exp_close = ExpectedState(
        expectation_id="exp-close",
        request_id="r1",
        session_id="s1",
        action_id="T002",
        target_identity="win-101",
        expectation_kind=ExpectationKind.WINDOW_CLOSED,
        expected_value=False,
        comparison_operator=ComparisonOperator.ABSENT,
        approved_observation_scope="win",
        required_backend="window",
    )
    ev_closed = verify_window_state(expectation=exp_close, window_info=_StubWin(found=False))
    assert ev_closed.comparison_status == ComparisonStatus.MATCH
