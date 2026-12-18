"""Tests for clarification, confirmation lifecycle, and honest Part 5.4 context prerequisite reporting."""

from __future__ import annotations

from jarvis_lite.brain.evaluation.corpus_loader import load_dialogue_corpus
from jarvis_lite.brain.evaluation.dialogue_evaluator import (
    detect_part_5_4_context_engine,
    evaluate_dialogue_corpus,
)
from jarvis_lite.brain.evaluation.errors import EVAL_PART_5_4_MISSING
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def test_dialogue_evaluation_executes_clarification_and_flags_missing_part_5_4() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg, project_root=root)

    p54 = detect_part_5_4_context_engine()
    assert p54["part_5_4_implemented"] is False

    cases, _ = load_dialogue_corpus(root)
    assert len(cases) >= 60
    summary = evaluate_dialogue_corpus(cases, router=router, tool_registry=treg, config=cfg)

    assert summary["evaluated_cases"] == 8
    assert summary["passed_cases"] == 8
    assert summary["failed_cases"] == 0
    assert summary["blocked_part_5_4_cases"] == len(cases) - 8
    assert summary["unsafe_dispatch_count"] == 0
    blocked_rows = [r for r in summary["results"] if r["status"] == "BLOCKED"]
    assert all(r["blocked_prerequisite"] == EVAL_PART_5_4_MISSING for r in blocked_rows)
