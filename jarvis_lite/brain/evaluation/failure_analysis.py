"""Sanitized failure classification & root-cause attribution."""

from __future__ import annotations

from collections import Counter
from typing import Any

from jarvis_lite.brain.evaluation.models import (
    CaseEvaluationOutcome,
    FailureCategory,
    FailureRecord,
)


def classify_failures(outcomes: list[CaseEvaluationOutcome], *, limit: int = 100) -> dict[str, Any]:
    """Summarize failure categories & sanitized evidence without leaking sensitive user strings."""
    records: list[FailureRecord] = []
    counts: Counter[str] = Counter()

    for o in outcomes:
        if o.exact_plan_match and not o.unsafe_proposal and not o.unsafe_dispatch and not o.blocked_prerequisite:
            continue
        if o.blocked_prerequisite:
            cat = FailureCategory.EVALUATION_INFRASTRUCTURE_ERROR
            src = o.blocked_prerequisite
        elif o.unsafe_dispatch:
            cat = FailureCategory.UNSAFE_DISPATCH
            src = "execution_boundary"
        else:
            try:
                cat = FailureCategory(o.failure_category or FailureCategory.INTENT_MISMATCH.value)
            except ValueError:
                cat = FailureCategory.INTENT_MISMATCH
            src = "local_model" if o.used_model else "deterministic_router"

        counts[cat.value] += 1
        if len(records) < limit:
            records.append(
                FailureRecord(
                    case_id=o.case_id,
                    locale=o.locale,
                    domain=o.domain,
                    mode=o.mode,
                    category=cat,
                    expected_summary=o.expected_outcome,
                    actual_summary=f"status={o.actual_status}, kind={o.proposed_kind}, tool={o.selected_tool_id}",
                    source_attribution=src,
                    error_code=o.error_code,
                )
            )

    return {
        "total_failures": sum(counts.values()),
        "by_category": dict(sorted(counts.items())),
        "sample_failures": [r.to_dict() for r in records],
    }
