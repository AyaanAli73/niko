"""Integration tests for inspect_windows CLI and WindowToolService + confirmation flow."""

from __future__ import annotations

import json
import platform
import unittest
from io import StringIO
from unittest.mock import patch

from scripts.inspect_windows import main as inspect_win_main


class TestWindowIntegration(unittest.TestCase):
    def test_inspect_windows_monitors_and_active_json(self) -> None:
        if platform.system() != "Windows":
            self.skipTest("Windows-only inspect_windows test.")
        with patch("sys.stdout", new_callable=StringIO) as buf:
            code = inspect_win_main(["--monitors", "--json"])
            self.assertEqual(code, 0)
            mons = json.loads(buf.getvalue())
            self.assertGreaterEqual(len(mons), 1)
            self.assertTrue(mons[0]["is_primary"])

        with patch("sys.stdout", new_callable=StringIO) as buf2:
            code2 = inspect_win_main(["--json"])
            self.assertEqual(code2, 0)
            wins = json.loads(buf2.getvalue())
            self.assertIsInstance(wins, list)


if __name__ == "__main__":
    unittest.main()
