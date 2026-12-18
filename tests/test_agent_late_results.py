"""Tests for Part 9.1 late-result rejection & untrusted event isolation."""

from __future__ import annotations

import pytest

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.models import AgentEventType
from jarvis_lite.agent.state import AgentState
from jarvis_lite.config.manager import ConfigurationManager


def test_late_qwen_or_worker_result_cannot_reopen_cancelled_job() -> None:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    job = ctrl.admit_job(
        request_id="req-late-1",
        session_id="s1",
        input_source="CLI_INTERACTIVE",
        original_request="Open Notepad",
    )
    old_id = job.job_id
    old_gen = job.generation

    ctrl.cancel_current_job("User cancelled")
    ctrl.finalize_job(
        job_id=old_id,
        job_generation=old_gen,
        terminal_state=AgentState.CANCELLED,
    )

    with pytest.raises(AgentError) as exc_late:
        ctrl.apply_event(
            job_id=old_id,
            job_generation=old_gen,
            event_type=AgentEventType.PLAN_READY,
            target_state=AgentState.EXECUTING,
        )
    assert exc_late.value.code == "LATE_RESULT_REJECTED"


def test_untrusted_event_rejected() -> None:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    job = ctrl.admit_job(
        request_id="req-untrust",
        session_id="s1",
        input_source="CLI_INTERACTIVE",
        original_request="Open Notepad",
    )
    with pytest.raises(AgentError) as exc_perm:
        ctrl.apply_event(
            job_id=job.job_id,
            job_generation=job.generation,
            event_type=AgentEventType.EXECUTION_STARTED,
            target_state=AgentState.EXECUTING,
            trusted_source=False,
        )
    assert exc_perm.value.code == "PERMISSION_DENIED"
