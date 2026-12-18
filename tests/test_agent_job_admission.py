"""Tests for Part 9.1 single active job admission & busy policy."""

from __future__ import annotations

import pytest

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.errors import AgentError
from jarvis_lite.config.manager import ConfigurationManager


def test_single_active_job_enforced_and_duplicate_request_id_rejected() -> None:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)

    job_a = ctrl.admit_job(
        request_id="req-a",
        session_id="s1",
        input_source="CLI_INTERACTIVE",
        original_request="Open Chrome",
    )

    with pytest.raises(AgentError) as exc_busy:
        ctrl.admit_job(
            request_id="req-b",
            session_id="s1",
            input_source="CLI_INTERACTIVE",
            original_request="Type Hello World",
        )
    assert exc_busy.value.code == "AGENT_BUSY"

    ctrl.finalize_job(
        job_id=job_a.job_id,
        job_generation=job_a.generation,
        terminal_state=ctrl.state.COMPLETED if hasattr(ctrl.state, "COMPLETED") else __import__("jarvis_lite.agent.state", fromlist=["AgentState"]).AgentState.COMPLETED,
    )

    # Duplicate request_id rejected even after completion
    with pytest.raises(AgentError) as exc_dup:
        ctrl.admit_job(
            request_id="req-a",
            session_id="s1",
            input_source="CLI_INTERACTIVE",
            original_request="Open Chrome",
        )
    assert exc_dup.value.code == "REQUEST_ALREADY_ADMITTED"
