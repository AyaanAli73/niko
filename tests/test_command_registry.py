"""Unit tests for CommandRegistry."""

from __future__ import annotations

import unittest

from jarvis_lite.commands.errors import AmbiguousAliasError, DuplicateCommandError
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.models import (
    CommandAvailability,
    CommandCategory,
    CommandDefinition,
)
from jarvis_lite.commands.registry import CommandRegistry


class TestCommandRegistry(unittest.TestCase):
    def test_builtin_registration_and_lookup(self) -> None:
        reg = CommandRegistry()
        register_builtin_commands(reg)
        self.assertIsNotNone(reg.get("system.memory"))
        self.assertEqual(reg.resolve_alias("system ki ram batao").command_id, "system.memory")
        self.assertEqual(reg.resolve_alias("रैम बताओ").command_id, "system.memory")

    def test_duplicate_command_id_rejected(self) -> None:
        reg = CommandRegistry()
        defn = CommandDefinition(
            command_id="test.one",
            display_name="One",
            description="Test",
            category=CommandCategory.GENERAL,
            aliases=("one",),
            handler=None,
        )
        reg.register(defn)
        with self.assertRaises(DuplicateCommandError):
            reg.register(defn)

    def test_ambiguous_alias_rejected(self) -> None:
        reg = CommandRegistry()
        reg.register(
            CommandDefinition(
                command_id="test.one",
                display_name="One",
                description="Test",
                category=CommandCategory.GENERAL,
                aliases=("shared",),
                handler=None,
            )
        )
        with self.assertRaises(AmbiguousAliasError):
            reg.register(
                CommandDefinition(
                    command_id="test.two",
                    display_name="Two",
                    description="Test",
                    category=CommandCategory.GENERAL,
                    aliases=("shared",),
                    handler=None,
                )
            )

    def test_category_and_availability_filtering(self) -> None:
        reg = CommandRegistry()
        register_builtin_commands(reg)
        available = reg.get_available_commands()
        self.assertTrue(all(c.availability == CommandAvailability.AVAILABLE for c in available))
        future = reg.list_by_category(CommandCategory.FUTURE_AUTOMATION)
        self.assertTrue(all(c.availability == CommandAvailability.NOT_IMPLEMENTED for c in future))


if __name__ == "__main__":
    unittest.main()
