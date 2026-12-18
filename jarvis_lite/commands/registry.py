"""Deterministic central command registry."""

from __future__ import annotations

from jarvis_lite.commands.errors import AmbiguousAliasError, DuplicateCommandError
from jarvis_lite.commands.models import (
    CommandAvailability,
    CommandCategory,
    CommandDefinition,
)


class CommandRegistry:
    """Stores and resolves registered JARVIS Lite commands and aliases."""

    def __init__(self) -> None:
        self._commands: dict[str, CommandDefinition] = {}
        self._aliases: dict[str, str] = {}

    def register(self, definition: CommandDefinition) -> None:
        """Register a command definition, rejecting duplicate IDs or aliases."""
        cid = definition.command_id.strip().lower()
        if cid in self._commands:
            raise DuplicateCommandError(f"Command '{cid}' is already registered.")

        if cid in self._aliases:
            raise AmbiguousAliasError(
                f"Command ID '{cid}' conflicts with existing alias for '{self._aliases[cid]}'."
            )

        seen_local: set[str] = set()
        for raw_alias in definition.aliases:
            alias = " ".join(raw_alias.strip().lower().split())
            if not alias or alias in seen_local:
                continue
            seen_local.add(alias)
            if alias in self._aliases and self._aliases[alias] != cid:
                raise AmbiguousAliasError(
                    f"Alias '{alias}' is already registered to '{self._aliases[alias]}'."
                )
            if alias in self._commands and alias != cid:
                raise AmbiguousAliasError(
                    f"Alias '{alias}' conflicts with command ID '{alias}'."
                )

        self._commands[cid] = definition
        self._aliases[cid] = cid
        for alias in seen_local:
            self._aliases[alias] = cid

    def get(self, command_id: str) -> CommandDefinition | None:
        return self._commands.get(command_id.strip().lower())

    def resolve_alias(self, phrase: str) -> CommandDefinition | None:
        key = " ".join(phrase.strip().lower().split())
        cid = self._aliases.get(key)
        return self._commands.get(cid) if cid else None

    def list_commands(self) -> list[CommandDefinition]:
        return sorted(self._commands.values(), key=lambda c: (c.category.value, c.command_id))

    def list_by_category(self, category: CommandCategory) -> list[CommandDefinition]:
        return [c for c in self.list_commands() if c.category == category]

    def get_available_commands(self) -> list[CommandDefinition]:
        return [
            c for c in self.list_commands() if c.availability == CommandAvailability.AVAILABLE
        ]

    def get_help(self, command_id_or_alias: str) -> CommandDefinition | None:
        return self.get(command_id_or_alias) or self.resolve_alias(command_id_or_alias)

    def all_matchable_phrases(self) -> list[str]:
        """Return all canonical IDs and aliases sorted longest-first for deterministic matching."""
        return sorted(self._aliases.keys(), key=lambda s: (-len(s.split()), -len(s), s))
