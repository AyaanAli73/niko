"""Trusted deterministic rule registry and rule-matching outcome contracts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from jarvis_lite.brain.intent_catalog import IntentCatalog
from jarvis_lite.brain.models import (
    ClarificationRequest,
    MatchConfidenceClass,
    NormalizedCommand,
)
from jarvis_lite.tools.registry import ToolRegistry


@dataclass(frozen=True)
class RuleMatchOutcome:
    """Result produced by a single deterministic domain rule matcher."""

    rule_id: str
    intent_id: str
    locale: str = "en"
    tool_id: str | None = None
    existing_command_id: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    positional_args: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    confidence_class: MatchConfidenceClass = MatchConfidenceClass.STRONG_RULE_MATCH
    evidence_reasons: tuple[str, ...] = ()
    clarification: ClarificationRequest | None = None
    error_code: str | None = None
    error_message: str = ""
    invalid_argument: bool = False
    unsupported_reason: str | None = None
    feature_unavailable: bool = False
    is_conversational_only: bool = False


RuleMatcherFn = Callable[[NormalizedCommand, dict[str, Any]], RuleMatchOutcome | None]


@dataclass(frozen=True)
class RuleDefinition:
    """Trusted registered deterministic rule definition."""

    rule_id: str
    intent_id: str
    locale: str
    pattern_summary: str
    supported_aliases: tuple[str, ...]
    target_tool_id: str | None
    required_slots: tuple[str, ...]
    priority: int
    specificity: int
    matcher: RuleMatcherFn
    enabled: bool = True

    def to_metadata_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "intent_id": self.intent_id,
            "locale": self.locale,
            "pattern_summary": self.pattern_summary,
            "supported_aliases": list(self.supported_aliases),
            "target_tool_id": self.target_tool_id,
            "required_slots": list(self.required_slots),
            "priority": self.priority,
            "specificity": self.specificity,
            "enabled": self.enabled,
        }


class RuleRegistry:
    """Authoritative registry validating rule uniqueness and tool compatibility."""

    def __init__(
        self,
        *,
        intent_catalog: IntentCatalog,
        tool_registry: ToolRegistry,
    ) -> None:
        self._intent_catalog = intent_catalog
        self._tool_registry = tool_registry
        self._rules: dict[str, RuleDefinition] = {}

    def register(self, rule: RuleDefinition) -> None:
        if rule.rule_id in self._rules:
            raise ValueError(f"Duplicate rule_id '{rule.rule_id}'.")
        if not self._intent_catalog.contains(rule.intent_id):
            raise ValueError(f"Rule '{rule.rule_id}' references unknown intent '{rule.intent_id}'.")
        if rule.target_tool_id is not None and not self._tool_registry.contains(rule.target_tool_id):
            raise ValueError(f"Rule '{rule.rule_id}' references unknown tool '{rule.target_tool_id}'.")
        if not callable(rule.matcher):
            raise ValueError(f"Rule '{rule.rule_id}' matcher must be callable.")
        self._rules[rule.rule_id] = rule

    def list_rules(self, *, enabled_only: bool = False) -> list[RuleDefinition]:
        rules = [r for r in self._rules.values() if not enabled_only or r.enabled]
        return sorted(rules, key=lambda r: (-r.priority, -r.specificity, r.rule_id))

    def get(self, rule_id: str) -> RuleDefinition | None:
        return self._rules.get(rule_id)

    def summarize(self) -> dict[str, Any]:
        all_rules = self.list_rules()
        return {
            "count": len(all_rules),
            "enabled_count": sum(1 for r in all_rules if r.enabled),
            "rules": [r.to_metadata_dict() for r in all_rules],
        }
