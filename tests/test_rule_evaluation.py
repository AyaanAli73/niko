"""Tests for isolated Rules-Only deterministic evaluation & Phase 06 voice safety boundary."""

from __future__ import annotations

import threading

from jarvis_lite.brain.evaluation.corpus_loader import load_split_corpus
from jarvis_lite.brain.evaluation.evaluation_runner import select_scope_records
from jarvis_lite.brain.evaluation.metrics import compute_suite_metrics
from jarvis_lite.brain.evaluation.models import EvaluationScope
from jarvis_lite.brain.evaluation.rule_evaluator import evaluate_rules_only
from jarvis_lite.brain.models import RoutingDecisionStatus, RoutingRequest
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _make_router() -> BrainRouter:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    return BrainRouter(tool_registry=treg, command_registry=creg, config=cfg, project_root=root)


def test_rules_only_evaluation_and_zero_unsafe_dispatch() -> None:
    root = resolve_project_root()
    router = _make_router()
    recs, _ = load_split_corpus(root, splits=("development",))
    dev_sub = select_scope_records(recs, scope=EvaluationScope.STANDARD)

    outcomes, interrupted = evaluate_rules_only(router, dev_sub)
    assert interrupted is False
    assert len(outcomes) == len(dev_sub)
    metrics = compute_suite_metrics(outcomes)
    assert metrics["abstention_and_safety_breakdown"]["unsafe_dispatch_count"] == 0
    assert metrics["literal_preservation_rate"]["rate_pct"] in {None, 100.0}
    assert metrics["exact_plan_accuracy"]["denominator"] == len(dev_sub)


def test_rules_evaluation_cooperative_cancellation_retains_partial() -> None:
    root = resolve_project_root()
    router = _make_router()
    recs, _ = load_split_corpus(root, splits=("development",))
    tok = threading.Event()
    tok.set()
    outcomes, interrupted = evaluate_rules_only(router, recs[:20], cancellation_token=tok)
    assert interrupted is True
    assert len(outcomes) == 0


def test_voice_boundary_requires_clarification_when_uncertain() -> None:
    router = _make_router()
    # Uncertain voice transcript must NOT blindly authorize execution
    low_req = RoutingRequest(
        original_text="Open Chrome",
        input_source="VOICE",
        locale_hint="en",
        session_id="voice-sess-1",
        recognition_confidence=0.35,
        recognition_uncertain=True,
    )
    low_dec = router.route(low_req, allow_planner_fallback=False)
    assert low_dec.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED
    assert low_dec.error_code == "VOICE_RECOGNITION_UNCERTAIN"
    assert low_dec.tool_proposal is None

    # Clear voice confidence preserves deterministic fast-path rule (proposal only, never executed)
    clear_req = RoutingRequest(
        original_text="Chrome kholo",
        input_source="VOICE",
        locale_hint="hinglish",
        session_id="voice-sess-1",
        recognition_confidence=0.94,
        recognition_uncertain=False,
    )
    clear_dec = router.route(clear_req, allow_planner_fallback=False)
    assert clear_dec.status == RoutingDecisionStatus.MATCHED
    assert clear_dec.executed is False
    assert clear_dec.tool_proposal is not None
    assert clear_dec.tool_proposal.tool_id == "apps.open"
