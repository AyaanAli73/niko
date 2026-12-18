"""Unit tests for Windows-safe command parser."""

from __future__ import annotations

import unittest

from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.parser import parse_command
from jarvis_lite.commands.registry import CommandRegistry


class TestCommandParser(unittest.TestCase):
    def setUp(self) -> None:
        self.reg = CommandRegistry()
        register_builtin_commands(self.reg)
        self.phrases = self.reg.all_matchable_phrases()

    def test_longest_alias_and_flags(self) -> None:
        parsed = parse_command("config --effective", "config --effective", self.phrases)
        self.assertEqual(parsed.matched_phrase, "config")
        self.assertEqual(parsed.flags, ("--effective",))

        parsed2 = parse_command("help resources", "help resources", self.phrases)
        self.assertEqual(parsed2.matched_phrase, "help")
        self.assertEqual(parsed2.positional_args, ("resources",))

    def test_negation_detected(self) -> None:
        for txt in ("Do not exit", "don't clear", "exit mat karo"):
            parsed = parse_command(txt, txt, self.phrases)
            self.assertTrue(parsed.is_negated, f"Expected negation for {txt}")

    def test_compound_command_detected(self) -> None:
        for txt in ("show ram and then clear", "ram && exit", "ram ; exit"):
            parsed = parse_command(txt, txt, self.phrases)
            self.assertTrue(parsed.is_compound, f"Expected compound for {txt}")


if __name__ == "__main__":
    unittest.main()
