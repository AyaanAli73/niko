"""Tests for Part 9.1 confirmation-required and clarification lifecycles."""

from __future__ import annotations

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.state import AgentState
from jarvis_lite.config.manager import ConfigurationManager


def test_confirmation_denied_never_executes_mutation() -> None:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    sinks: list[int] = []

    res = ctrl.run_typed_job(
        request_id="req-conf-1",
        session_id="s1",
        user_text="Delete temp file",
        plan_fn=lambda _j: {"tool_id": "files.delete", "requires_confirmation": True, "confirmed": False, "approval_denied": True},
        execute_fn=lambda _j: (sinks.append(1), None)[1],  # type: ignore[return-value]
    )
    assert res.terminal_state == AgentState.CANCELLED
    assert res.cancellation_status == "CONFIRMATION_DENIED"
    assert len(sinks) == 0


def test_clarification_returns_without_executing() -> None:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    sinks: list[int] = []

    res = ctrl.run_typed_job(
        request_id="req-clar-1",
        session_id="s1",
        user_text="Save button par click karo",
        plan_fn=lambda _j: {"requires_clarification": True, "message": "Two Save buttons found."},
        execute_fn=lambda _j: (sinks.append(1), None)[1],  # type: ignore[return-value]
    )
    assert res.action_outcome == "CLARIFICATION_REQUIRED"
    assert len(sinks) == 0
