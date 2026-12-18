"""Security regression tests verifying invalid AI proposals cause zero ToolExecutor invocations."""

from __future__ import annotations

import pytest

from jarvis_lite.brain.local_model.models import InferenceResult
from jarvis_lite.brain.planning import StructuredPlannerOrchestrator
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry


class _StubModelSvc:
    def __init__(self, raw_json: str, *, truncated: bool = False) -> None:
        self._raw = raw_json
        self._truncated = truncated

    def inspect_status(self, *, verify_assets: bool = False):
        return {"state": "UNLOADED", "flags": {"CONFIGURED": True, "AVAILABLE": True}}

    def generate_structured(self, **kwargs):
        return InferenceResult(
            request_id=kwargs["request_id"],
            model_id="qwen2_5_0_5b_instruct_q4_k_m",
            runtime_id="llama_cpp",
            status="OK",
            generated_text=self._raw,
            finish_reason="length" if self._truncated else "stop",
            truncated=self._truncated,
        )


def test_invalid_or_malformed_or_truncated_proposals_never_queue_or_execute(monkeypatch) -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"ai": {"enabled": True, "planner": {"enabled": True, "execution_mode": "confirm_each_action"}}}
    ).config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)

    exec_calls = {"count": 0}
    orig_exec = ToolExecutor.execute

    def _spy_exec(self, req, ctx):
        exec_calls["count"] += 1
        return orig_exec(self, req, ctx)

    monkeypatch.setattr(ToolExecutor, "execute", _spy_exec)

    bad_outputs = [
        ("Open Notepad", 'Here is JSON: {"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"notepad"}}', False),
        ("Open Notepad", '{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"notepad"}}', True),
        ("Open Notepad", '{"schema_version":1,"kind":"action","tool_id":"windows.run_powershell","arguments":{}}', False),
        ("Shutdown PC", '{"schema_version":1,"kind":"action","tool_id":"power.shutdown","arguments":{}}', False),
        ("Chrome mat kholo", '{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"google_chrome"}}', False),
        ("What is Python?", '{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"vscode"}}', False),
    ]

    for idx, (user_txt, raw_out, is_trunc) in enumerate(bad_outputs):
        orch = StructuredPlannerOrchestrator(
            tool_registry=treg,
            config=cfg,
            model_service=_StubModelSvc(raw_out, truncated=is_trunc),
        )
        res = orch.plan_request(user_text=user_txt, request_id=f"sec-{idx}", session_id="sec-sess")
        assert res["ok"] is False
        assert res.get("pending_proposal") is None
        assert res["tool_execution_performed"] is False

    assert exec_calls["count"] == 0


@pytest.mark.parametrize(
    "override",
    [
        {"ai": {"planner": {"rules_first": False}}},
        {"ai": {"planner": {"allow_fuzzy_tool_resolution": True}}},
        {"ai": {"planner": {"allow_nested_workflows": True}}},
        {"ai": {"planner": {"allow_runtime_native_tools": True}}},
        {"ai": {"planner": {"allow_automatic_mutation_retry": True}}},
        {"ai": {"planner": {"log_model_proposals": True}}},
        {"ai": {"planner": {"max_proposal_actions": 3}}},
        {"ai": {"planner": {"execution_mode": "approved_low_risk"}}},
        {"ai": {"planner": {"require_intent_grounding": False}}},
        {"ai": {"planner": {"require_argument_grounding": False}}},
    ],
)
def test_config_validator_blocks_unsafe_ai_planner_overrides(override: dict) -> None:
    cm = ConfigurationManager(project_root=resolve_project_root())
    with pytest.raises(ConfigurationValidationError):
        cm.load(runtime_overrides=override)
