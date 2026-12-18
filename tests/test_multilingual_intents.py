"""Tests for English/Hindi/Hinglish semantic equivalence and 250-case corpus evaluation."""

from __future__ import annotations

import json
from pathlib import Path

from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry
from scripts.benchmark_router import evaluate_corpus


def _make_router() -> BrainRouter:
    cfg = ConfigurationManager().load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    return BrainRouter(tool_registry=treg, command_registry=creg, config=cfg)


def test_multilingual_semantic_equivalence_groups() -> None:
    r = _make_router()

    app_proposals = [r.route(u).tool_proposal for u in ("Open Chrome", "Chrome kholo", "क्रोम खोलो")]
    assert all(p is not None and p.tool_id == "apps.open" and p.arguments == {"alias": "google_chrome"} for p in app_proposals)

    vol_proposals = [
        r.route(u).tool_proposal
        for u in ("Set volume to 40", "Volume chalis kar do", "आवाज़ ४० प्रतिशत कर दो")
    ]
    assert all(p is not None and p.tool_id == "audio.set_volume" and p.arguments == {"percent": 40} for p in vol_proposals)

    srch_en = r.route("Search YouTube for Python").tool_proposal
    srch_hin = r.route("YouTube pe Python dhundo").tool_proposal
    assert srch_en is not None and srch_hin is not None
    assert srch_en.tool_id == srch_hin.tool_id == "browser.search_youtube"
    assert srch_en.arguments["query"] == srch_hin.arguments["query"] == "Python"


def test_bilingual_command_corpus_accuracy_and_safety() -> None:
    corpus_path = Path("tests/fixtures/commands/corpus.jsonl")
    assert corpus_path.is_file()
    records = [json.loads(line) for line in corpus_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(records) >= 200

    router = _make_router()
    ev = evaluate_corpus(router, records)
    assert ev["negation_false_proposal_count"] == 0
    assert ev["status_accuracy_pct"] == 100.0
    assert ev["intent_accuracy_pct"] == 100.0
    assert ev["tool_accuracy_pct"] == 100.0
    assert ev["argument_accuracy_pct"] == 100.0
    assert ev["clarification_accuracy_pct"] == 100.0
