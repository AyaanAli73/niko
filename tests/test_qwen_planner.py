"""Tests for Part 9.2 LocalQwenPlannerAdapter (using fake LocalModelService)."""

from __future__ import annotations

from dataclasses import replace

from jarvis_lite.agent.planner import MultiStepPlanner
from jarvis_lite.brain.local_model.models import InferenceResult
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


class _FakeModelService:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def generate(self, _req) -> InferenceResult:
        txt = self._responses[min(self.calls, len(self._responses) - 1)]
        self.calls += 1
        return InferenceResult(
            request_id="r1",
            model_id="qwen2.5-0.5b",
            runtime_id="llama_cpp",
            status="OK",
            generated_text=txt,
        )


def test_qwen_disabled_returns_fallback_without_error() -> None:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    planner = MultiStepPlanner(config=cfg, tool_registry=reg, model_service=None)
    # Force multi-step reasoning instruction not handled by simple deterministic rules
    res = planner.plan("Prepare my workspace by checking active window then adjusting setup", job_id="jq1")
    assert res.status == "FALLBACK_REQUIRED"
    assert res.fallback_required is True
    assert res.used_model is False


def test_qwen_valid_plan_and_single_repair() -> None:
    cfg = ConfigurationManager().load().config
    cfg_ai = replace(cfg, ai=replace(cfg.ai, enabled=True))
    reg = register_builtin_tools(ToolRegistry())

    fake = _FakeModelService(
        [
            '{"output_type": "plan", "goal": "bad", "steps": [{"step_id": "s1", "tool_id": "fake.tool", "arguments": {}}]}',
            '{"output_type": "plan", "goal": "Check window and open notepad", "steps": ['
            '{"step_id": "s1", "tool_id": "windows.active", "arguments": {}, "depends_on": []}, '
            '{"step_id": "s2", "tool_id": "apps.open", "arguments": {"alias": "notepad"}, "depends_on": ["s1"]}'
            "]}",
        ]
    )
    planner = MultiStepPlanner(config=cfg_ai, tool_registry=reg, model_service=fake)
    res = planner.plan("Inspect active window then open notepad", job_id="jq2")
    assert fake.calls == 2
    assert res.status == "READY"
    assert res.used_model is True
    assert res.validated_plan is not None
    assert res.validated_plan.requires_confirmation is True
