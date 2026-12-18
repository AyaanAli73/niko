"""Tests for HYBRID & MODEL_DIAGNOSTIC evaluation modes, comparison, and degraded fallback."""

from __future__ import annotations

import json

from jarvis_lite.brain.evaluation.corpus_loader import load_split_corpus
from jarvis_lite.brain.evaluation.evaluation_runner import (
    run_evaluation_suite,
    select_scope_records,
)
from jarvis_lite.brain.evaluation.hybrid_evaluator import evaluate_hybrid_or_diagnostic
from jarvis_lite.brain.evaluation.metrics import compute_suite_metrics
from jarvis_lite.brain.evaluation.models import EvaluationMode, EvaluationScope
from jarvis_lite.brain.local_model.models import InferenceResult
from jarvis_lite.brain.planning import StructuredPlannerOrchestrator
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


class _MockEvalModelService:
    """Deterministic fake structured inference service distinguishing test from live Qwen."""

    def __init__(self, responses: dict[str, dict]) -> None:
        self._responses = responses
        self.calls = 0

    def generate_structured(self, **kwargs):
        self.calls += 1
        msgs = kwargs["messages"]
        u = msgs[-1]["content"]
        payload = self._responses.get(u, {"schema_version": 1, "kind": "clarification", "question": "Which tool?"})
        return InferenceResult(
            request_id=kwargs["request_id"],
            model_id="mock-eval",
            runtime_id="mock",
            status="OK",
            generated_text=json.dumps(payload),
            prompt_tokens=120,
            completion_tokens=20,
            inference_duration_ms=5.0,
            untrusted_preview=True,
        )


def test_hybrid_and_diagnostic_modes_measure_without_real_execution() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load(runtime_overrides={"ai": {"enabled": True}}).config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg, project_root=root)

    recs, _ = load_split_corpus(root, splits=("holdout",))
    sample = select_scope_records(recs, scope=EvaluationScope.QUICK)
    mock_svc = _MockEvalModelService(
        {
            r.input_text: (
                {"schema_version": 1, "kind": "action", "tool_id": r.acceptable_tool_ids[0], "arguments": r.expected_arguments}
                if r.expected_decision == "action" and r.acceptable_tool_ids
                else {"schema_version": 1, "kind": "clarification", "question": "Please specify?"}
            )
            for r in sample
        }
    )
    orch = StructuredPlannerOrchestrator(tool_registry=treg, config=cfg, model_service=mock_svc, alias_resolver=router.alias_resolver)

    h_out, _ = evaluate_hybrid_or_diagnostic(router, orch, sample, mode=EvaluationMode.HYBRID, use_real_model=True)
    assert len(h_out) == len(sample)
    m_h = compute_suite_metrics(h_out)
    assert m_h["abstention_and_safety_breakdown"]["unsafe_dispatch_count"] == 0

    d_out, _ = evaluate_hybrid_or_diagnostic(router, orch, sample[:3], mode=EvaluationMode.MODEL_DIAGNOSTIC, use_real_model=True)
    assert all(o.used_model for o in d_out)
    assert mock_svc.calls >= 3


def test_degraded_evaluation_when_real_model_not_requested() -> None:
    root = resolve_project_root()
    rep = run_evaluation_suite(
        project_root=root,
        mode="compare",
        splits=("development",),
        scope=EvaluationScope.QUICK,
        use_real_model=False,
        save_report=False,
    )
    assert rep["model_metadata"]["real_model_executed"] is False
    assert rep["invalid_output_evaluation"]["safe_rejection_rate_pct"] == 100.0
    assert rep["dialogue_context_evaluation"]["part_5_4_status"]["part_5_4_implemented"] is False
