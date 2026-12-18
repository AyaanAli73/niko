"""Integration tests for Part 9.1 TTS-failure resilience & health diagnostics."""

from __future__ import annotations

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.state import AgentState
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
)


def test_tts_failure_does_not_retry_desktop_action() -> None:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    exec_count = [0]

    def _exec(job):
        exec_count[0] += 1
        return ActionResult(
            request_id=job.request_id,
            tool_id="apps.launch",
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message="Notepad launched.",
        )

    def _failing_tts(_job, _msg):
        raise RuntimeError("Audio device unavailable")

    res = ctrl.run_typed_job(
        request_id="req-tts-fail",
        session_id="s1",
        user_text="Open Notepad",
        plan_fn=lambda _j: {"tool_id": "apps.launch"},
        execute_fn=_exec,
        speak_fn=_failing_tts,
    )
    assert exec_count[0] == 1
    assert res.terminal_state == AgentState.COMPLETED
    assert res.action_outcome == "VERIFIED"
    assert res.speech_delivery_status == "TTS_FAILED_TEXT_DELIVERED"


def test_health_report_includes_agent_controller() -> None:
    report = run_health_check()
    ids = {c.identifier: c for c in report.components}
    assert "agent_controller" in ids
    assert ids["agent_controller"].verified is True
