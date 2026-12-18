"""Integration tests for CommandService.execute_decision, CLI --route-only, JarvisApplication, and doctor."""

from __future__ import annotations

import io
import json
from unittest.mock import patch

from jarvis_lite.brain.models import RoutingDecisionStatus
from jarvis_lite.commands.models import CommandResultStatus, InputSource
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.interface.cli import main as cli_main


def test_cli_route_only_json_returns_decision_without_execution() -> None:
    buf = io.StringIO()
    with patch("jarvis_lite.tools.executor.ToolExecutor.execute", side_effect=AssertionError("Must not execute during --route-only")):
        code = cli_main(["--route-only", "--command", "Chrome kholo", "--json"], output_stream=buf)
    assert code == 0
    payload = json.loads(buf.getvalue())
    assert payload["status"] == "MATCHED"
    assert payload["tool_proposal"]["tool_id"] == "apps.open"
    assert payload["tool_proposal"]["arguments"] == {"alias": "google_chrome"}
    assert payload["executed"] is False


def test_application_route_and_execute_decision_pipeline() -> None:
    app = JarvisApplication()
    app.initialize(
        runtime_overrides={
            "audio": {"enabled": True},
            "automation": {"enabled": True, "system_controls_enabled": True},
        }
    )
    try:
        dec = app.command_service.route_only("Volume chalis kar do", dry_run=True, input_source=InputSource.CLI_ONESHOT)
        assert dec.status == RoutingDecisionStatus.MATCHED
        assert dec.tool_proposal is not None
        assert dec.tool_proposal.tool_id == "audio.set_volume"
        assert dec.tool_proposal.arguments == {"percent": 40}

        res = app.command_service.execute_decision(dec, raw_text="Volume chalis kar do", input_source=InputSource.CLI_ONESHOT)
        assert res.status == CommandResultStatus.SUCCESS
        assert res.command_id == "audio.set_volume"
    finally:
        app.shutdown()


def test_doctor_reports_brain_router_healthy_and_local_ai_evaluated() -> None:
    report = run_health_check()
    comps = {c.identifier: c for c in report.components}
    assert "brain_router" in comps
    assert comps["brain_router"].implemented is True
    assert comps["brain_router"].status == "HEALTHY"
    assert any(tok in comps["brain_router"].message for tok in ("planner=DISABLED", "planner=AVAILABLE", "planner=HEALTHY", "planner=NOT_CONFIGURED"))
    assert "local_ai" in comps
    assert comps["local_ai"].implemented is True
    assert comps["local_ai"].status in {"DISABLED", "HEALTHY", "WARNING"}
