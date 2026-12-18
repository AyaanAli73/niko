"""Unit tests for CommandExecutor and pre-execution validation."""

from __future__ import annotations

import logging
import threading
import unittest

from jarvis_lite.commands.executor import CommandExecutor
from jarvis_lite.commands.models import (
    CommandAvailability,
    CommandCategory,
    CommandContext,
    CommandDefinition,
    CommandRequest,
    CommandResultStatus,
    InputSource,
    ParsedCommand,
    RiskLevel,
)
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.session.manager import SessionManager


class TestCommandExecutor(unittest.TestCase):
    def _make_ctx(self, *, cancelled: bool = False, source: InputSource = InputSource.CLI_INTERACTIVE) -> CommandContext:
        token = threading.Event()
        if cancelled:
            token.set()
        return CommandContext(
            request=CommandRequest(original_text="test", input_source=source),
            config_manager=ConfigurationManager(),
            session_manager=SessionManager(),
            registry=None,
            logger=logging.getLogger("jarvis_lite.test"),
            cancellation_token=token,
        )

    def test_handler_exception_isolated(self) -> None:
        def boom(_ctx: CommandContext, _parsed: ParsedCommand):
            raise ValueError("simulated crash")

        defn = CommandDefinition(
            command_id="test.boom",
            display_name="Boom",
            description="Crash test",
            category=CommandCategory.GENERAL,
            aliases=("boom",),
            handler=boom,
        )
        res = CommandExecutor().execute(
            defn, ParsedCommand("boom", "boom", "boom"), self._make_ctx()
        )
        self.assertEqual(res.status, CommandResultStatus.FAILED)
        self.assertEqual(res.error_code, "HANDLER_EXCEPTION")
        self.assertIsNotNone(res.duration_ms)

    def test_cancellation_respected(self) -> None:
        defn = CommandDefinition(
            command_id="test.ok",
            display_name="OK",
            description="OK",
            category=CommandCategory.GENERAL,
            aliases=("ok",),
            handler=lambda _c, _p: None,  # type: ignore[arg-type]
        )
        res = CommandExecutor().execute(
            defn, ParsedCommand("ok", "ok", "ok"), self._make_ctx(cancelled=True)
        )
        self.assertEqual(res.status, CommandResultStatus.CANCELLED)

    def test_sensitive_risk_and_clear_oneshot_rejected(self) -> None:
        defn = CommandDefinition(
            command_id="test.sensitive",
            display_name="Sensitive",
            description="Sensitive",
            category=CommandCategory.GENERAL,
            aliases=("sens",),
            handler=lambda _c, _p: None,  # type: ignore[arg-type]
            risk_level=RiskLevel.SENSITIVE,
        )
        res = CommandExecutor().execute(
            defn, ParsedCommand("sens", "sens", "sens"), self._make_ctx()
        )
        self.assertEqual(res.status, CommandResultStatus.INVALID_INPUT)
        self.assertEqual(res.error_code, "PERMISSION_REQUIRED")

        clear_defn = CommandDefinition(
            command_id="session.clear",
            display_name="Clear",
            description="Clear",
            category=CommandCategory.SESSION,
            aliases=("clear",),
            handler=lambda _c, _p: None,  # type: ignore[arg-type]
            availability=CommandAvailability.AVAILABLE,
        )
        res2 = CommandExecutor().execute(
            clear_defn,
            ParsedCommand("clear", "clear", "clear"),
            self._make_ctx(source=InputSource.CLI_ONESHOT),
        )
        self.assertEqual(res2.status, CommandResultStatus.INVALID_INPUT)
        self.assertEqual(res2.error_code, "INTERACTIVE_ONLY")


if __name__ == "__main__":
    unittest.main()
