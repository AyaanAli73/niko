"""Tests for Part 9.1 independent emergency-stop latch, cleanup gating, & reset."""

from __future__ import annotations

import pytest

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.errors import AgentError
from jarvis_lite.config.manager import ConfigurationManager


def test_emergency_stop_blocks_admission_and_requires_explicit_clean_reset() -> None:
    cfg = ConfigurationManager().load().config
    speech_stopped = [False]
    mic_suspended = [False]
    ctrl = AgentController(
        config=cfg,
        speech_stopper=lambda: (speech_stopped.__setitem__(0, True), True)[1],
        mic_suspender=lambda: (mic_suspended.__setitem__(0, True), True)[1],
    )

    st = ctrl.trigger_emergency_stop("User pressed Ctrl+Alt+F12")
    assert st["latched"] is True
    assert speech_stopped[0] is True
    assert mic_suspended[0] is True

    with pytest.raises(AgentError) as exc_adm:
        ctrl.admit_job(
            request_id="req-blocked",
            session_id="s1",
            input_source="CLI_INTERACTIVE",
            original_request="Open Notepad",
        )
    assert exc_adm.value.code == "EMERGENCY_STOP_ACTIVE"

    with pytest.raises(AgentError) as exc_perm:
        ctrl.reset_emergency_stop(explicit_approval=False)
    assert exc_perm.value.code == "PERMISSION_DENIED"

    rst = ctrl.reset_emergency_stop(explicit_approval=True)
    assert rst["reset"] is True
    assert ctrl.emergency_stop.is_latched is False
