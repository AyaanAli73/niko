"""End-to-end mocked integration tests for CLI commands, health doctor integration, and clean shutdown."""

from __future__ import annotations

import io
import json
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.interface.cli import main as cli_main


def test_cli_model_status_and_disabled_preview_never_load_model(tmp_path: Path) -> None:
    cfg = ConfigurationManager().load().config
    out = io.StringIO()
    rc = cli_main(["--command", "model status", "--json"], output_stream=out)
    assert rc == 0
    payload = json.loads(out.getvalue())
    assert payload["command_id"] == "model.status"
    assert payload["data"]["flags"]["IMPLEMENTED"] is True
    assert payload["data"]["flags"]["CONFIGURED"] is cfg.ai.enabled
    assert payload["data"]["flags"]["READY"] is False

    # Isolated project root without local config -> [ai].enabled = false default
    out_dis = io.StringIO()
    rc_dis = cli_main(["--command", "explain CPU", "--model-preview", "--json"], project_root=tmp_path, output_stream=out_dis)
    assert rc_dis == 1
    p_dis = json.loads(out_dis.getvalue())
    assert p_dis["used_model"] is False
    assert p_dis["tool_execution_performed"] is False

    # Fast-path deterministic command under --model-preview uses zero model calls
    out2 = io.StringIO()
    rc2 = cli_main(["--command", "open notepad", "--model-preview", "--json"], output_stream=out2)
    assert rc2 == 0
    p2 = json.loads(out2.getvalue())
    assert p2["used_model"] is False
    assert p2["tool_execution_performed"] is False
    assert p2["routing_decision"]["status"] == "MATCHED"


def test_health_reports_local_ai_truthfully_without_loading(tmp_path: Path) -> None:
    cfg = ConfigurationManager().load().config
    report = run_health_check()
    comp = next((c for c in report.components if c.identifier == "local_ai"), None)
    assert comp is not None
    assert comp.implemented is True
    assert comp.status in ({"HEALTHY", "WARNING"} if cfg.ai.enabled else {"DISABLED"})

    report_disabled = run_health_check(project_root=tmp_path)
    comp_disabled = next((c for c in report_disabled.components if c.identifier == "local_ai"), None)
    assert comp_disabled is not None
    assert comp_disabled.status == "DISABLED"


def test_application_shutdown_calls_planner_shutdown(tmp_path: Path, monkeypatch) -> None:
    app = JarvisApplication()
    app.initialize()
    called = {"count": 0}
    orig_shutdown = getattr(app.brain_router.planner_provider, "shutdown", None)

    def _wrapped_shutdown():
        called["count"] += 1
        if orig_shutdown:
            return orig_shutdown()
        return True, None

    monkeypatch.setattr(app.brain_router.planner_provider, "shutdown", _wrapped_shutdown)
    app.shutdown()
    assert called["count"] == 1
