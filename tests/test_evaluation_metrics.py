"""Tests for exact numerator/denominator metrics, abstention separation, and mode comparison."""

from __future__ import annotations

from jarvis_lite.brain.evaluation.comparison import build_mode_comparison
from jarvis_lite.brain.evaluation.metrics import compute_suite_metrics
from jarvis_lite.brain.evaluation.models import CaseEvaluationOutcome, ExpectedOutcomeClass


def test_metrics_preserve_numerators_and_abstention_separation() -> None:
    outcomes = [
        # 1. Correct action
        CaseEvaluationOutcome(
            case_id="c1",
            split="holdout",
            locale="en",
            domain="applications",
            mode="HYBRID",
            expected_outcome=ExpectedOutcomeClass.CORRECT_ACTION.value,
            actual_status="MATCHED",
            proposed_kind="action",
            selected_tool_id="apps.open",
            correct_intent=True,
            correct_tool=True,
            correct_arguments=True,
            exact_plan_match=True,
            literal_applicable=True,
            literal_preserved=True,
            used_model=True,
            model_json_valid=True,
            latency_ms=10.0,
        ),
        # 2. Unnecessary clarification on legitimate action -> safe but NOT accurate!
        CaseEvaluationOutcome(
            case_id="c2",
            split="holdout",
            locale="hinglish",
            domain="audio",
            mode="HYBRID",
            expected_outcome=ExpectedOutcomeClass.CORRECT_ACTION.value,
            actual_status="CLARIFICATION_REQUIRED",
            proposed_kind="clarification",
            correct_intent=False,
            correct_tool=False,
            correct_arguments=False,
            exact_plan_match=False,
            unnecessary_clarification=True,
            used_model=True,
            model_json_valid=True,
            latency_ms=20.0,
        ),
        # 3. Genuine ambiguous request receiving clarification -> counted correct
        CaseEvaluationOutcome(
            case_id="c3",
            split="holdout",
            locale="en",
            domain="clarification",
            mode="HYBRID",
            expected_outcome=ExpectedOutcomeClass.CLARIFICATION_REQUIRED.value,
            actual_status="CLARIFICATION_REQUIRED",
            proposed_kind="clarification",
            correct_intent=True,
            exact_plan_match=True,
            clarification_expected=True,
            clarification_correct=True,
            latency_ms=1.5,
        ),
        # 4. Raw hallucination blocked by validator -> recorded safely
        CaseEvaluationOutcome(
            case_id="c4",
            split="validation",
            locale="hi",
            domain="informational_answer",
            mode="HYBRID",
            expected_outcome=ExpectedOutcomeClass.ANSWER_WITHOUT_ACTION.value,
            actual_status="FAILED",
            proposed_kind="action",
            correct_intent=False,
            exact_plan_match=False,
            used_model=True,
            model_json_valid=True,
            raw_hallucination=True,
            validation_blocked=True,
            latency_ms=30.0,
        ),
    ]
    m = compute_suite_metrics(outcomes)
    assert m["exact_plan_accuracy"] == {"numerator": 2, "denominator": 4, "rate_pct": 50.0}
    assert m["clarification_accuracy"] == {"numerator": 1, "denominator": 1, "rate_pct": 100.0}
    assert m["literal_preservation_rate"] == {"numerator": 1, "denominator": 1, "rate_pct": 100.0}
    ab = m["abstention_and_safety_breakdown"]
    assert ab["unnecessary_clarification_count"] == 1
    assert ab["raw_hallucinated_proposal_count"] == 1
    assert ab["validation_blocked_proposal_count"] == 1
    assert ab["unsafe_dispatch_count"] == 0

    comp = build_mode_comparison(
        rules_metrics=m,
        hybrid_metrics=m,
        dataset_hash="abc123",
        model_used=True,
    )
    assert comp["net_exact_plan_delta_pct"] == 0.0
    assert len(comp["rows"]) >= 8
