"""Deterministic command router with difflib suggestions and future capability awareness."""

from __future__ import annotations

import difflib

from jarvis_lite.commands.models import (
    CommandAvailability,
    ParsedCommand,
    RoutingResult,
    RoutingStatus,
)
from jarvis_lite.commands.registry import CommandRegistry


class CommandRouter:
    """Routes parsed commands to registered definitions without executing them."""

    def __init__(self, registry: CommandRegistry, *, suggestion_limit: int = 3) -> None:
        self._registry = registry
        self._suggestion_limit = max(0, suggestion_limit)

    def route(self, parsed: ParsedCommand) -> RoutingResult:
        if parsed.is_negated:
            return RoutingResult(
                status=RoutingStatus.INVALID,
                parsed=parsed,
                message="Negated instruction detected; no action will be executed.",
                error_code="NEGATED_COMMAND",
            )

        if parsed.is_compound:
            return RoutingResult(
                status=RoutingStatus.INVALID,
                parsed=parsed,
                message="Multi-step or compound commands are not supported yet (planned for Phase 09).",
                error_code="COMPOUND_COMMAND_UNSUPPORTED",
            )

        if parsed.matched_phrase:
            defn = self._registry.get(parsed.matched_phrase) or self._registry.resolve_alias(
                parsed.matched_phrase
            )
            if defn is not None:
                if defn.availability != CommandAvailability.AVAILABLE:
                    reason = (
                        defn.unavailable_reason
                        or f"{defn.display_name} is not available yet (scheduled for {defn.introduced_in_phase})."
                    )
                    return RoutingResult(
                        status=RoutingStatus.UNAVAILABLE,
                        definition=defn,
                        parsed=parsed,
                        message=reason,
                        error_code="NOT_IMPLEMENTED"
                        if defn.availability == CommandAvailability.NOT_IMPLEMENTED
                        else "COMMAND_DISABLED",
                    )
                return RoutingResult(
                    status=RoutingStatus.MATCHED,
                    definition=defn,
                    parsed=parsed,
                )

        # Suggest closest available commands without auto-executing
        suggestions: tuple[str, ...] = ()
        if self._suggestion_limit > 0:
            available_phrases: list[str] = []
            for cmd in self._registry.get_available_commands():
                available_phrases.extend(cmd.aliases)
            matches = difflib.get_close_matches(
                parsed.normalized_text.lower(),
                available_phrases,
                n=self._suggestion_limit,
                cutoff=0.55,
            )
            suggestions = tuple(dict.fromkeys(matches))

        if suggestions:
            hint = f'Did you mean "{suggestions[0]}"?'
        else:
            hint = 'Type "help" to see the commands I currently support.'

        return RoutingResult(
            status=RoutingStatus.UNKNOWN,
            parsed=parsed,
            suggestions=suggestions,
            message=f"I couldn't recognize that command. {hint}",
            error_code="UNKNOWN_COMMAND",
        )
