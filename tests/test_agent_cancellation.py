"""Tests for Part 9.1 cooperative job cancellation, speech stop, & no-active-job safety."""

from __future__ import annotations

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.state import AgentState
from jarvis_lite.config.manager import ConfigurationManager


def test_cancel_when_idle_returns_no_active_job() -> None:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    res = ctrl.cancel_current_job()
    assert res["cancelled"] is False
    assert res["error_code"] == "NO_ACTIVE_JOB"
    assert ctrl.state == AgentState.IDLE


def test_stop_speaking_does_not_erase_completed_result() -> None:
    cfg = ConfigurationManager().load().config
    stopped = [False]
    ctrl = AgentController(config=cfg, speech_stopper=lambda: (stopped.__setitem__(0, True), True)[1])

    res = ctrl.run_typed_job(
        request_id="req-sp-1",
        session_id="s1",
        user_text="Status",
        plan_fn=lambda _j: {"informational_only": True, "message": "All systems ready."},
        speak_fn=lambda _j, _m: "SPOKEN",
    )
    stop_res = ctrl.stop_speaking()
    assert stop_res["stopped"] is True
    assert stopped[0] is True
    assert res.terminal_state == AgentState.COMPLETED
    assert ctrl.get_recent_history()[-1]["action_outcome"] == "VERIFIED"
