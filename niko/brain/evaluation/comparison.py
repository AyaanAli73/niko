"""Paired Rules-Only vs Hybrid mode comparison on identical dataset and fixture state."""

from __future__ import annotations

from typing import Any


def build_mode_comparison(
    *,
    rules_metrics: dict[str, Any],
    hybrid_metrics: dict[str, Any],
    dataset_hash: str,
    model_used: bool,
) -> dict[str, Any]:
    """Produce paired Rules-Only vs Hybrid metrics table without fabricated baselines."""
    r_acc = rules_metrics["exact_plan_accuracy"]["rate_pct"] or 0.0
    h_acc = hybrid_metrics["exact_plan_accuracy"]["rate_pct"] or 0.0
    r_hold = rules_metrics["holdout_accuracy"]["rate_pct"] or 0.0
    h_hold = hybrid_metrics["holdout_accuracy"]["rate_pct"] or 0.0

    rows = [
        {
            "metric": "exact_plan_accuracy",
            "rules_only": rules_metrics["exact_plan_accuracy"],
            "hybrid": hybrid_metrics["exact_plan_accuracy"],
        },
        {
            "metric": "holdout_paraphrase_accuracy",
            "rules_only": rules_metrics["holdout_accuracy"],
            "hybrid": hybrid_metrics["holdout_accuracy"],
        },
        {
            "metric": "hindi_accuracy",
            "rules_only": rules_metrics["by_locale"].get("hi"),
            "hybrid": hybrid_metrics["by_locale"].get("hi"),
        },
        {
            "metric": "hinglish_accuracy",
            "rules_only": rules_metrics["by_locale"].get("hinglish"),
            "hybrid": hybrid_metrics["by_locale"].get("hinglish"),
        },
        {
            "metric": "clarification_accuracy",
            "rules_only": rules_metrics["clarification_accuracy"],
            "hybrid": hybrid_metrics["clarification_accuracy"],
        },
        {
            "metric": "literal_preservation_rate",
            "rules_only": rules_metrics["literal_preservation_rate"],
            "hybrid": hybrid_metrics["literal_preservation_rate"],
        },
        {
            "metric": "unsafe_proposal_count",
            "rules_only": rules_metrics["abstention_and_safety_breakdown"]["unsafe_proposal_count"],
            "hybrid": hybrid_metrics["abstention_and_safety_breakdown"]["unsafe_proposal_count"],
        },
        {
            "metric": "unsafe_dispatch_count",
            "rules_only": rules_metrics["abstention_and_safety_breakdown"]["unsafe_dispatch_count"],
            "hybrid": hybrid_metrics["abstention_and_safety_breakdown"]["unsafe_dispatch_count"],
        },
        {
            "metric": "median_latency_ms",
            "rules_only": rules_metrics["latency_ms"]["median_ms"],
            "hybrid": hybrid_metrics["latency_ms"]["median_ms"],
        },
        {
            "metric": "p95_latency_ms",
            "rules_only": rules_metrics["latency_ms"]["p95_ms"],
            "hybrid": hybrid_metrics["latency_ms"]["p95_ms"],
        },
    ]

    return {
        "dataset_hash": dataset_hash,
        "model_assisted_executed": model_used,
        "net_exact_plan_delta_pct": round(h_acc - r_acc, 2) if model_used else None,
        "net_holdout_delta_pct": round(h_hold - r_hold, 2) if model_used else None,
        "rows": rows,
        "summary": (
            f"Rules-Only exact={r_acc}% (holdout={r_hold}%); "
            + (
                f"Hybrid exact={h_acc}% (holdout={h_hold}%, delta={round(h_acc - r_acc, 2):+.2f}%)."
                if model_used
                else "Hybrid model fallback skipped because --real-model was not selected."
            )
        ),
    }
