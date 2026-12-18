"""Tests for compact PlannerPromptBuilder, validated few-shot examples, and token-budget fitting."""

from __future__ import annotations

import pytest

from jarvis_lite.brain.planning.catalog_selector import CandidateSelector
from jarvis_lite.brain.planning.errors import AI_CONTEXT_LIMIT_EXCEEDED, AIPlannerError
from jarvis_lite.brain.planning.prompt_builder import (
    PlannerPromptBuilder,
    validate_few_shot_examples,
)
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def test_reviewed_examples_pass_real_registry_validation() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    examples = validate_few_shot_examples(treg, cfg)
    assert len(examples) >= 4
    assert any(ex[2].get("tool_id") == "apps.open" for ex in examples)
    assert any(ex[2].get("kind") == "clarification" for ex in examples)
    assert any(ex[2].get("kind") == "answer" for ex in examples)


def test_prompt_builder_fits_1024_token_budget_without_truncating_user_text() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    selector = CandidateSelector(tool_registry=treg, config=cfg)
    cands, _snap = selector.select_candidates(user_text="I need my code editor.", request_id="pb-1")

    pb = PlannerPromptBuilder()
    built = pb.build_messages(
        user_text="I need my code editor.",
        candidates=cands,
        tool_registry=treg,
        config=cfg,
        effective_context_tokens=1024,
        reserved_output_tokens=128,
    )
    assert len(built.messages) == 2
    assert built.messages[0]["role"] == "system"
    assert built.messages[1]["content"] == "I need my code editor."
    assert built.budget_checked is True
    assert built.estimated_prompt_tokens + 128 + 32 <= 1024


def test_prompt_builder_rejects_impossibly_tiny_context_without_truncating_user_input() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    cands, _ = CandidateSelector(tool_registry=treg, config=cfg).select_candidates(
        user_text="Open Notepad " * 80,
        request_id="pb-fail",
    )
    pb = PlannerPromptBuilder()
    with pytest.raises(AIPlannerError) as exc:
        pb.build_messages(
            user_text="Open Notepad " * 80,
            candidates=cands,
            tool_registry=treg,
            config=cfg,
            effective_context_tokens=128,
            reserved_output_tokens=64,
        )
    assert exc.value.error_code == AI_CONTEXT_LIMIT_EXCEEDED
