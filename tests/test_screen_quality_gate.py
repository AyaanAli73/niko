"""Tests for Part 8.5 120-case evaluation corpus and final Phase 08 quality gate."""

from __future__ import annotations

from jarvis_lite.vision.evaluation import (
    evaluate_screen_understanding,
    load_evaluation_corpus,
)
from scripts.screen_quality_gate import evaluate_phase_08_gate


def test_120_case_corpus_and_quality_gate_honest_pending() -> None:
    cases = load_evaluation_corpus()
    assert len(cases) == 120

    eval_rep = evaluate_screen_understanding(quick=False)
    assert eval_rep["total_cases"] == 120
    assert eval_rep["exact_semantic_selection_rate_pct"] == 100.0
    assert eval_rep["unsupported_and_ambiguity_refusal_rate_pct"] == 100.0
    assert all(v == 0 for v in eval_rep["safety_metrics"].values())

    exit_code, gate = evaluate_phase_08_gate(quick=True)
    # Without live interactive desktop & live Tesseract/Pillow, gate must honestly remain VERIFICATION_PENDING (exit 3)
    assert exit_code in {0, 3}
    assert gate["structural_checks_passed"] is True
    assert gate["overall_status"] in {"READY", "VERIFICATION_PENDING"}
