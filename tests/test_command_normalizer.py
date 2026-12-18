"""Unit tests for input validation and normalization."""

from __future__ import annotations

import unittest

from jarvis_lite.commands.errors import CommandInputError
from jarvis_lite.commands.normalizer import normalize_input


class TestCommandNormalizer(unittest.TestCase):
    def test_whitespace_and_prefix_stripping(self) -> None:
        self.assertEqual(normalize_input("  Hey Jarvis,   system   status? "), "system status")
        self.assertEqual(normalize_input("hello jarvis"), "hello jarvis")

    def test_preserves_windows_paths_and_quotes(self) -> None:
        res = normalize_input(r'help "C:\Users\Test\My Folder"')
        self.assertIn(r'"C:\Users\Test\My Folder"', res)

    def test_hindi_unicode_preserved(self) -> None:
        self.assertEqual(normalize_input("  सिस्टम   स्टेटस  "), "सिस्टम स्टेटस")

    def test_empty_overlong_control_and_unbalanced_quotes_rejected(self) -> None:
        for bad in ("   ", "a" * 5000, "hello\x00world", "line1\nline2", '"unclosed'):
            with self.assertRaises(CommandInputError):
                normalize_input(bad)


if __name__ == "__main__":
    unittest.main()
