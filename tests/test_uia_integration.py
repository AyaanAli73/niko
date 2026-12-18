"""Integration tests for Part 8.1 CLI commands, doctor health, and ToolExecutor isolation."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.commands.models import CommandResultStatus, InputSource
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check


def test_vision_commands_and_doctor_screen_observation(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    app = JarvisApplication(project_root=root)
    app.initialize()
    try:
        res_st = app.command_service.process_text(
            "Screen status", input_source=InputSource.CLI_INTERACTIVE
        )
        assert res_st.status == CommandResultStatus.SUCCESS
        assert res_st.command_id == "vision.status"
        assert res_st.data["enabled"] is False

        # When disabled by default, Inspect active window is cleanly blocked
        res_obs = app.command_service.process_text(
            "Inspect active window", input_source=InputSource.CLI_INTERACTIVE
        )
        assert res_obs.status in {CommandResultStatus.NOT_AVAILABLE, CommandResultStatus.FAILED}
        assert res_obs.error_code == "OBSERVATION_DISABLED"

        res_clr = app.command_service.process_text(
            "Clear screen observation", input_source=InputSource.CLI_INTERACTIVE
        )
        assert res_clr.status == CommandResultStatus.SUCCESS

        doc = run_health_check(project_root=root)
        comps = {c.identifier: c for c in doc.components}
        assert "screen_observation" in comps
        assert comps["screen_observation"].implemented is True
        assert comps["screen_observation"].available is True
    finally:
        app.shutdown()
