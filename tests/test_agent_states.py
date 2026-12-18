"""Tests for Part 9.1 AgentState guarded transitions, voice/typed lifecycles, & terminal states."""

from __future__ import annotations

import pytest

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.models import AgentEventType
from jarvis_lite.agent.state import ALLOWED_TRANSITIONS, AgentState
from jarvis_lite.config.manager import ConfigurationManager


def test_all_states_have_transition_rules_and_illegal_rejected() -> None:
    assert set(ALLOWED_TRANSITIONS.keys()) == set(AgentState)
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)

    job = ctrl.admit_job(
        request_id="req-v1",
        session_id="s1",
        input_source="VOICE",
        original_request="Chrome kholo",
        voice_capture=True,
    )
    assert ctrl.state == AgentState.LISTENING

    ctrl.apply_event(
        job_id=job.job_id,
        job_generation=job.generation,
        event_type=AgentEventType.CAPTURE_COMPLETED,
        target_state=AgentState.TRANSCRIBING,
    )
    ctrl.apply_event(
        job_id=job.job_id,
        job_generation=job.generation,
        event_type=AgentEventType.TRANSCRIPT_READY,
        target_state=AgentState.PLANNING,
    )

    with pytest.raises(AgentError) as exc_info:
        ctrl.apply_event(
            job_id=job.job_id,
            job_generation=job.generation,
            event_type=AgentEventType.SPEECH_FINISHED,
            target_state=AgentState.LISTENING,
        )
    assert exc_info.value.code == "ILLEGAL_TRANSITION"

    res = ctrl.finalize_job(
        job_id=job.job_id,
        job_generation=job.generation,
        terminal_state=AgentState.COMPLETED,
        action_outcome="UNVERIFIED",
        verification_status="UNVERIFIED",
    )
    assert res.terminal_state == AgentState.COMPLETED
    assert res.verification_status == "UNVERIFIED"
    assert ctrl.state == AgentState.IDLE
