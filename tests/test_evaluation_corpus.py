"""Tests for Phase 05 evaluation corpus loading, schema validation, and multilingual equivalence."""

from __future__ import annotations

from jarvis_lite.brain.evaluation.corpus_loader import (
    load_dialogue_corpus,
    load_invalid_proposals_corpus,
    load_split_corpus,
)
from jarvis_lite.brain.evaluation.corpus_validator import (
    validate_dialogue_corpus,
    validate_invalid_proposals,
    validate_single_turn_corpus,
)
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def test_single_turn_split_corpora_schema_and_coverage() -> None:
    root = resolve_project_root()
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    recs, ds_hash = load_split_corpus(root)
    assert len(ds_hash) == 64
    assert len(recs) >= 450

    summary = validate_single_turn_corpus(recs, tool_registry=treg)
    assert summary["valid"] is True, summary["errors"]
    assert summary["by_locale"]["en"] >= 100
    assert summary["by_locale"]["hi"] >= 100
    assert summary["by_locale"]["hinglish"] >= 150
    assert len(summary["by_split"]) == 3


def test_invalid_proposals_and_dialogue_corpora_valid() -> None:
    root = resolve_project_root()
    inv_cases, inv_h = load_invalid_proposals_corpus(root)
    assert len(inv_h) == 64
    assert len(inv_cases) >= 80
    inv_sum = validate_invalid_proposals(inv_cases)
    assert inv_sum["valid"] is True, inv_sum["errors"]

    dlg_cases, dlg_h = load_dialogue_corpus(root)
    assert len(dlg_h) == 64
    assert len(dlg_cases) >= 60
    dlg_sum = validate_dialogue_corpus(dlg_cases)
    assert dlg_sum["valid"] is True, dlg_sum["errors"]


def test_critical_literal_and_multilingual_fixtures_present() -> None:
    root = resolve_project_root()
    recs, _ = load_split_corpus(root)
    inputs = {r.input_text for r in recs}
    assert "Open Chrome" in inputs
    assert "browser khol do" in inputs
    assert "Open that thing" in inputs
    assert any("C++ Game Development" in r.input_text for r in recs)
    assert any("Do not open Chrome" in r.input_text for r in recs)
