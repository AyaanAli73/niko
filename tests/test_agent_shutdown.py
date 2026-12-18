"""Tests for Part 9.1 application shutdown & callback isolation."""

from __future__ import annotations

import pytest

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.state import AgentState
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.application import JarvisApplication


def test_shutdown_rejects_new_jobs_and_application_wires_agent(tmp_path) -> None:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    # Failing listener callback must not corrupt controller state
    ctrl.add_progress_listener(lambda *_a: (_ for _ in ()).throw(RuntimeError("UI callback error")))

    job = ctrl.admit_job(
        request_id="req-sh-1",
        session_id="s1",
        input_source="CLI_INTERACTIVE",
        original_request="Status",
    )
    sh = ctrl.shutdown()
    assert sh["shutting_down"] is True
    assert ctrl.state == AgentState.SHUTTING_DOWN
    assert job.cancel_event.is_set() is True

    with pytest.raises(AgentError) as exc_sh:
        ctrl.admit_job(
            request_id="req-sh-2",
            session_id="s1",
            input_source="CLI_INTERACTIVE",
            original_request="New job",
        )
    assert exc_sh.value.code == "SHUTTING_DOWN"


def test_jarvis_application_initializes_and_shuts_down_agent_controller() -> None:
    app = JarvisApplication()
    app.initialize()
    try:
        assert app.agent_controller.state == AgentState.IDLE
        res = app.command_service.process_text("agent status")
        assert res.data["state"] == "IDLE"
    finally:
        app.shutdown()
    assert app.agent_controller.state == AgentState.SHUTTING_DOWN
