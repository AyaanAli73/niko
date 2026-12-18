"""Dataset split integrity & anti-leakage checks across development, validation, holdout, and prompts."""

from __future__ import annotations

from typing import Any

from jarvis_lite.brain.evaluation.models import CorpusRecord
from jarvis_lite.brain.planning.prompt_builder import _DOMAIN_EXAMPLES


def _norm_key(text: str) -> str:
    return " ".join(text.strip().lower().split())


def verify_split_isolation(records: list[CorpusRecord]) -> dict[str, Any]:
    """Verify strict holdout isolation across paraphrase families, normalized text, and few-shot prompts."""
    families_by_split: dict[str, set[str]] = {"development": set(), "validation": set(), "holdout": set()}
    inputs_by_split: dict[str, set[str]] = {"development": set(), "validation": set(), "holdout": set()}

    for rec in records:
        if rec.split in families_by_split:
            families_by_split[rec.split].add(rec.paraphrase_family)
            inputs_by_split[rec.split].add(_norm_key(rec.input_text))

    leakage_errors: list[str] = []

    for other in ("development", "validation"):
        fam_overlap = families_by_split["holdout"] & families_by_split[other]
        if fam_overlap:
            leakage_errors.append(
                f"Holdout paraphrase_family overlap with {other}: {sorted(fam_overlap)}"
            )
        txt_overlap = inputs_by_split["holdout"] & inputs_by_split[other]
        if txt_overlap:
            leakage_errors.append(
                f"Holdout exact input text overlap with {other}: {len(txt_overlap)} entries"
            )

    # Ensure no holdout prompt text was copied into production PlannerPromptBuilder few-shot examples
    prompt_examples_norm = {_norm_key(ex_text) for _, ex_text, _ in _DOMAIN_EXAMPLES}
    prompt_overlap = inputs_by_split["holdout"] & prompt_examples_norm
    if prompt_overlap:
        leakage_errors.append(
            f"Holdout input leaked into production PlannerPromptBuilder._DOMAIN_EXAMPLES: {sorted(prompt_overlap)}"
        )

    return {
        "isolated": len(leakage_errors) == 0,
        "errors": leakage_errors,
        "split_sizes": {k: len(inputs_by_split[k]) for k in ("development", "validation", "holdout")},
        "unique_families": {k: len(families_by_split[k]) for k in ("development", "validation", "holdout")},
    }
