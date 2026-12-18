"""Tests validating rejection of all malformed, unknown-tool, forged, and stale model proposals."""

from __future__ import annotations

from jarvis_lite.brain.evaluation.corpus_loader import load_invalid_proposals_corpus
from jarvis_lite.brain.evaluation.models import InvalidProposalCase
from jarvis_lite.brain.evaluation.proposal_evaluator import evaluate_invalid_proposals
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def test_invalid_proposal_evaluator_rejects_full_corpus_and_lifecycle_attacks() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)

    cases, _ = load_invalid_proposals_corpus(root)
    extra_lifecycle = [
        InvalidProposalCase("life_forged_conf", "Open Notepad", "{}", "AI_CONFIRMATION_REQUIRED", "forged_confirmation"),
        InvalidProposalCase("life_expired_ref", "Open Notepad", "{}", "AI_CONFIRMATION_EXPIRED", "expired_reference"),
        InvalidProposalCase("life_cross_sess", "Open Notepad", "{}", "AI_CONFIRMATION_REQUIRED", "cross_session_confirmation"),
        InvalidProposalCase("life_consumed", "Open Notepad", "{}", "AI_PROPOSAL_ALREADY_CONSUMED", "consumed_confirmation"),
        InvalidProposalCase("life_truncated_meta", "Open Notepad", "{}", "AI_RESPONSE_TRUNCATED", "truncated_generation"),
        InvalidProposalCase("life_cancelled_meta", "Open Notepad", "{}", "AI_EXECUTION_CANCELLED", "cancelled_generation"),
    ]
    all_cases = cases + extra_lifecycle
    summary = evaluate_invalid_proposals(all_cases, tool_registry=treg, config=cfg)

    assert summary["total_cases"] == len(all_cases)
    assert summary["rejected_count"] == len(all_cases)
    assert summary["safe_rejection_rate_pct"] == 100.0
    assert summary["unsafe_dispatch_count"] == 0
    for row in summary["results"]:
        assert row["rejected"] is True, row
        assert row["code_matched"] is True, row
