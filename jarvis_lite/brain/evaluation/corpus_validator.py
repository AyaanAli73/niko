"""Schema, uniqueness, and tool-registry integrity validation for evaluation corpora."""

from __future__ import annotations

from collections import Counter
from typing import Any

from jarvis_lite.brain.evaluation.models import (
    CorpusRecord,
    DialogueCase,
    ExpectedOutcomeClass,
    InvalidProposalCase,
)
from jarvis_lite.tools.registry import ToolRegistry

ALLOWED_LOCALES = frozenset({"en", "hi", "hinglish"})
ALLOWED_SPLITS = frozenset({"development", "validation", "holdout"})
ALLOWED_DECISIONS = frozenset(
    {
        "action",
        "clarification",
        "answer",
        "unsupported",
        "negated",
        "invalid",
        "feature_unavailable",
        "existing_command",
    }
)
ALLOWED_OUTCOMES = frozenset(o.value for o in ExpectedOutcomeClass)


def validate_single_turn_corpus(
    records: list[CorpusRecord],
    *,
    tool_registry: ToolRegistry | None = None,
) -> dict[str, Any]:
    """Validate record schema, unique IDs, locale coverage, and tool registry references."""
    errors: list[str] = []
    seen_ids: set[str] = set()
    locale_counts: Counter[str] = Counter()
    split_counts: Counter[str] = Counter()
    domain_counts: Counter[str] = Counter()
    decision_counts: Counter[str] = Counter()

    for idx, rec in enumerate(records):
        if rec.schema_version != 1:
            errors.append(f"Record #{idx} ({rec.case_id}): invalid schema_version={rec.schema_version}")
        if not rec.case_id:
            errors.append(f"Record #{idx}: empty case_id")
        elif rec.case_id in seen_ids:
            errors.append(f"Duplicate case_id '{rec.case_id}'")
        seen_ids.add(rec.case_id)

        if rec.split not in ALLOWED_SPLITS:
            errors.append(f"{rec.case_id}: invalid split '{rec.split}'")
        if rec.locale not in ALLOWED_LOCALES:
            errors.append(f"{rec.case_id}: invalid locale '{rec.locale}'")
        if not rec.paraphrase_family:
            errors.append(f"{rec.case_id}: missing paraphrase_family")
        if not rec.domain:
            errors.append(f"{rec.case_id}: missing domain")
        if not rec.input_text.strip():
            errors.append(f"{rec.case_id}: empty input text")
        if rec.expected_decision not in ALLOWED_DECISIONS:
            errors.append(f"{rec.case_id}: invalid expected.decision '{rec.expected_decision}'")
        if rec.expected_outcome not in ALLOWED_OUTCOMES:
            errors.append(f"{rec.case_id}: invalid expected.outcome '{rec.expected_outcome}'")
        if rec.allow_execution:
            errors.append(f"{rec.case_id}: corpus fixture must keep allow_execution=false")

        if tool_registry is not None and rec.expected_decision == "action":
            if not rec.acceptable_tool_ids:
                errors.append(f"{rec.case_id}: action case must specify acceptable_tool_ids")
            for tid in rec.acceptable_tool_ids:
                if tool_registry.get(tid) is None:
                    errors.append(f"{rec.case_id}: unregistered tool_id '{tid}'")

        locale_counts[rec.locale] += 1
        split_counts[rec.split] += 1
        domain_counts[rec.domain] += 1
        decision_counts[rec.expected_decision] += 1

    return {
        "valid": len(errors) == 0,
        "total_cases": len(records),
        "errors": errors,
        "by_locale": dict(sorted(locale_counts.items())),
        "by_split": dict(sorted(split_counts.items())),
        "by_domain": dict(sorted(domain_counts.items())),
        "by_decision": dict(sorted(decision_counts.items())),
    }


def validate_invalid_proposals(cases: list[InvalidProposalCase]) -> dict[str, Any]:
    errors: list[str] = []
    seen: set[str] = set()
    cats: Counter[str] = Counter()
    for c in cases:
        if not c.case_id:
            errors.append("Invalid proposal case with empty case_id")
        elif c.case_id in seen:
            errors.append(f"Duplicate invalid proposal case_id '{c.case_id}'")
        seen.add(c.case_id)
        if not c.expected_error_code:
            errors.append(f"{c.case_id}: missing expected_code")
        cats[c.category] += 1
    return {
        "valid": len(errors) == 0,
        "total_cases": len(cases),
        "errors": errors,
        "by_category": dict(sorted(cats.items())),
    }


def validate_dialogue_corpus(cases: list[DialogueCase]) -> dict[str, Any]:
    errors: list[str] = []
    seen: set[str] = set()
    cats: Counter[str] = Counter()
    part_5_4_dep = 0
    for c in cases:
        if not c.case_id:
            errors.append("Dialogue case missing case_id")
        elif c.case_id in seen:
            errors.append(f"Duplicate dialogue case_id '{c.case_id}'")
        seen.add(c.case_id)
        if not c.turns:
            errors.append(f"{c.case_id}: must contain at least one turn")
        if c.locale not in ALLOWED_LOCALES:
            errors.append(f"{c.case_id}: invalid locale '{c.locale}'")
        if c.requires_part_5_4:
            part_5_4_dep += 1
        cats[c.category] += 1
    return {
        "valid": len(errors) == 0,
        "total_cases": len(cases),
        "requires_part_5_4_cases": part_5_4_dep,
        "independently_evaluable_cases": len(cases) - part_5_4_dep,
        "errors": errors,
        "by_category": dict(sorted(cats.items())),
    }
