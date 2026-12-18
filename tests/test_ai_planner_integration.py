"""End-to-end integration tests for CLI --plan-only, confirm/cancel flow, fast-path bypass, & doctor."""

from __future__ import annotations

import io
import json
from pathlib import Path

from jarvis_lite.brain.local_model.models import InferenceResult
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.interface.cli import main as cli_main
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.tools.executor import ToolExecutor


def test_cli_plan_only_preserves_fast_path_and_never_executes(monkeypatch) -> None:
    exec_calls = {"count": 0}

    def _fail_if_executed(self, req, ctx):
        exec_calls["count"] += 1
        raise AssertionError("--plan-only must never invoke ToolExecutor")

    monkeypatch.setattr(ToolExecutor, "execute", _fail_if_executed)

    # Case A/B deterministic fast path stays fast path without loading model
    out1 = io.StringIO()
    rc1 = cli_main(["--command", "Open Chrome", "--plan-only", "--json"], output_stream=out1)
    assert rc1 == 0
    d1 = json.loads(out1.getvalue())
    assert d1["used_model"] is False
    assert d1["tool_execution_performed"] is False
    assert d1["routing_decision"]["route_type"] == "DETERMINISTIC_RULE"
    assert d1["routing_decision"]["tool_proposal"]["tool_id"] == "apps.open"

    # Case D structured JSON unknown tool rejected cleanly
    out_unk = io.StringIO()
    rc_unk = cli_main(
        ["--command", '{"schema_version":1,"kind":"action","tool_id":"unknown.tool","arguments":{}}', "--plan-only", "--json"],
        output_stream=out_unk,
    )
    assert rc_unk == 0
    d_unk = json.loads(out_unk.getvalue())
    assert d_unk["routing_decision"]["status"] == "INVALID_ARGUMENT"
    assert d_unk["tool_execution_performed"] is False
    assert exec_calls["count"] == 0


def test_end_to_end_confirm_and_cancel_hybrid_flow_with_stubbed_model(monkeypatch) -> None:
    app = JarvisApplication()
    app.initialize(
        runtime_overrides={
            "ai": {
                "enabled": True,
                "planner": {
                    "enabled": True,
                    "execution_mode": "confirm_each_action",
                },
            }
        }
    )
    try:
        svc = getattr(app.brain_router.planner_provider, "service", None)
        assert svc is not None

        monkeypatch.setattr(
            svc,
            "generate_structured",
            lambda **kw: InferenceResult(
                request_id=kw["request_id"],
                model_id="qwen2_5_0_5b_instruct_q4_k_m",
                runtime_id="llama_cpp",
                status="OK",
                generated_text='{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"notepad"}}',
                finish_reason="stop",
            ),
        )
        exec_spy = []

        def _mock_exec(req, ctx):
            exec_spy.append(req)
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.VERIFIED,
                safe_message="Mocked Notepad started",
                observed_state={"alias": "notepad"},
            )

        monkeypatch.setattr(app.tool_executor, "execute", _mock_exec)

        # 1. User utters unseen paraphrase -> queued for confirmation ONLY (0 executions!)
        res_plan = app.command_service.process_text("Could you launch Windows Notepad for me?")
        assert res_plan.status.value == "REQUIRES_CONFIRMATION"
        pid = res_plan.data["pending_proposal"]["proposal_id"]
        assert len(exec_spy) == 0

        # 2. User confirms explicitly -> executes via ToolExecutor once
        res_conf = app.command_service.process_text(f"planner confirm {pid}")
        assert res_conf.status.value == "SUCCESS"
        assert len(exec_spy) == 1
        assert "open kar diya hai" in res_conf.message

        # 3. Re-confirming consumed ID is blocked cleanly
        res_dup = app.command_service.process_text(f"planner confirm {pid}")
        assert res_dup.status.value != "SUCCESS"
        assert len(exec_spy) == 1
    finally:
        app.shutdown()


def test_doctor_reports_ai_planner_without_loading_model(tmp_path: Path) -> None:
    report = run_health_check()
    comp = next((c for c in report.components if c.identifier == "ai_planner"), None)
    assert comp is not None
    assert comp.implemented is True
    assert comp.status in {"DISABLED", "HEALTHY", "WARNING"}
