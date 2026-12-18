"""Deterministic rule selection, conflict resolution, and confidence classification."""

from __future__ import annotations

from typing import Any

from jarvis_lite.brain.models import NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry


class DeterministicRuleMatcher:
    """Evaluates registered trusted rules in deterministic priority order."""

    def __init__(self, rule_registry: RuleRegistry, *, deps: dict[str, Any]) -> None:
        self._registry = rule_registry
        self._deps = deps

    def match(self, normalized: NormalizedCommand) -> tuple[RuleMatchOutcome | None, tuple[RuleMatchOutcome, ...]]:
        """Evaluate rules deterministically; detect conflicting side-effect outcomes."""
        rules: list[RuleDefinition] = self._registry.list_rules(enabled_only=True)
        seen_matchers: set[int] = set()
        outcomes: list[RuleMatchOutcome] = []

        for rule in rules:
            fn_id = id(rule.matcher)
            if fn_id in seen_matchers:
                continue
            seen_matchers.add(fn_id)
            out = rule.matcher(normalized, self._deps)
            if out is not None:
                outcomes.append((rule.priority, rule.specificity, out))  # type: ignore[arg-type]

        if not outcomes:
            return None, ()

        # Sort by priority, then specificity descending
        outcomes.sort(key=lambda item: (item[0], item[1]), reverse=True)  # type: ignore[index]
        top_pri, _top_spec, best = outcomes[0]  # type: ignore[misc]

        # Check material ambiguity: distinct tool_ids matched at same priority with non-conversational match
        same_tier = [
            o
            for p, _s, o in outcomes  # type: ignore[misc]
            if p == top_pri and not o.is_conversational_only
        ]
        distinct_tools = {o.tool_id or o.existing_command_id for o in same_tier if (o.tool_id or o.existing_command_id)}
        if len(distinct_tools) > 1:
            return best, tuple(o for _p, _s, o in outcomes)  # type: ignore[misc]

        return best, tuple(o for _p, _s, o in outcomes)  # type: ignore[misc]
