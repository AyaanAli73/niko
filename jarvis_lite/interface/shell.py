"""Interactive terminal command loop for JARVIS Lite."""

from __future__ import annotations

import os
import sys
from typing import TextIO

from jarvis_lite.commands.models import InputSource
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.interface.banner import render_banner
from jarvis_lite.interface.formatter import format_result_text


def _safe_write(stream: TextIO, text: str) -> None:
    try:
        stream.write(text)
        stream.flush()
    except UnicodeEncodeError:
        enc = getattr(stream, "encoding", None) or "ascii"
        safe = text.encode(enc, errors="replace").decode(enc, errors="replace")
        stream.write(safe)
        stream.flush()


class InteractiveShell:
    """Interactive terminal REPL bound to JarvisApplication."""

    def __init__(
        self,
        app: JarvisApplication,
        *,
        input_stream: TextIO | None = None,
        output_stream: TextIO | None = None,
        show_banner: bool | None = None,
        use_color: bool | None = None,
    ) -> None:
        self._app = app
        self._in = input_stream if input_stream is not None else sys.stdin
        self._out = output_stream if output_stream is not None else sys.stdout
        cfg = app.snapshot.config
        self._show_banner = cfg.shell.show_banner if show_banner is None else show_banner
        self._use_color = (
            (cfg.shell.color_enabled and self._out.isatty())
            if use_color is None
            else use_color
        )
        self._prompt = cfg.shell.prompt

    def _clear_terminal(self) -> bool:
        if not self._out.isatty():
            return False
        if os.name == "nt":
            _safe_write(self._out, "\033[2J\033[H")
            return True
        _safe_write(self._out, "\033[2J\033[H")
        return True

    def run(self) -> int:
        """Run the interactive command loop until exit or EOF."""
        self._app.mark_running()

        if self._show_banner:
            health = run_health_check(config_manager=self._app._config_manager)
            banner = render_banner(
                self._app.snapshot,
                foundation_ready=health.foundation_ready,
                use_color=self._use_color,
            )
            _safe_write(self._out, banner + "\n")

        while not self._app.session_manager.state.exit_requested:
            try:
                _safe_write(self._out, self._prompt)
                line = self._in.readline()
                if line == "":
                    # EOF reached
                    _safe_write(self._out, "\n")
                    break
            except KeyboardInterrupt:
                _safe_write(self._out, "\nInput cancelled.\n")
                continue
            except EOFError:
                _safe_write(self._out, "\n")
                break

            stripped = line.rstrip("\r\n")
            if not stripped.strip():
                continue

            result = self._app.command_service.process_text(
                stripped,
                input_source=InputSource.CLI_INTERACTIVE,
            )

            if result.presentation_action == "clear_screen":
                cleared = self._clear_terminal()
                if not cleared:
                    _safe_write(
                        self._out,
                        "JARVIS > Terminal clearing is unavailable on non-interactive streams.\n\n",
                    )
                continue

            formatted = format_result_text(result, use_color=self._use_color)
            _safe_write(self._out, f"\n{formatted}\n\n")

            if result.presentation_action == "exit_session":
                break

        return 0
