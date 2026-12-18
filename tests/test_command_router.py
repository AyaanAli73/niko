"""Unit tests for CommandRouter."""

from __future__ import annotations

import unittest

from niko.commands.handlers import register_builtin_commands
from niko.commands.models import RoutingStatus
from niko.commands.parser import parse_command
from niko.commands.registry import CommandRegistry
from niko.commands.router import CommandRouter


class TestCommandRouter(unittest.TestCase):
    def setUp(self) -> None:
        self.reg = CommandRegistry()
        register_builtin_commands(self.reg)
        self.router = CommandRouter(self.reg, suggestion_limit=3)
        self.phrases = self.reg.all_matchable_phrases()

    def test_unknown_command_provides_suggestion_without_executing(self) -> None:
        parsed = parse_command("sytem stat", "sytem stat", self.phrases)
        routing = self.router.route(parsed)
        self.assertEqual(routing.status, RoutingStatus.UNKNOWN)
        self.assertIn("system status", routing.suggestions)

    def test_future_capability_returns_unavailable(self) -> None:
        parsed = parse_command("play a video", "play a video", self.phrases)
        routing = self.router.route(parsed)
        self.assertEqual(routing.status, RoutingStatus.UNAVAILABLE)
        self.assertIn("Phase 03", routing.message)


if __name__ == "__main__":
    unittest.main()
