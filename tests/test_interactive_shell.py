"""Tests for InteractiveShell using injected streams."""

from __future__ import annotations

import unittest
from io import StringIO

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.interface.shell import InteractiveShell


class TestInteractiveShell(unittest.TestCase):
    def test_interactive_session_blank_lines_and_exit(self) -> None:
        app = JarvisApplication()
        app.initialize()
        try:
            in_stream = StringIO("\n   \nhello jarvis\nram\nplay a video\nexit\n")
            out_stream = StringIO()
            shell = InteractiveShell(
                app,
                input_stream=in_stream,
                output_stream=out_stream,
                show_banner=True,
                use_color=False,
            )
            code = shell.run()
            self.assertEqual(code, 0)
            output = out_stream.getvalue()
            self.assertIn("J A R V I S  L I T E", output)
            self.assertIn("Phase 03", output)
            self.assertIn("Goodbye", output)
        finally:
            app.shutdown()

    def test_eof_exits_cleanly(self) -> None:
        app = JarvisApplication()
        app.initialize()
        try:
            shell = InteractiveShell(
                app,
                input_stream=StringIO(""),
                output_stream=StringIO(),
                show_banner=False,
                use_color=False,
            )
            self.assertEqual(shell.run(), 0)
        finally:
            app.shutdown()


if __name__ == "__main__":
    unittest.main()
