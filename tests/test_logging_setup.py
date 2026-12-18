"""Unit tests for rotating logging and privacy redaction."""

from __future__ import annotations

import logging
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.config.schema import LoggingConfig
from jarvis_lite.core.logging_setup import (
    LOGGER_NAMESPACE,
    redact_sensitive_fields,
    sanitize_log_message,
    setup_logging,
)


def _log_cfg(enabled: bool = True, level: str = "INFO", console: bool = False) -> LoggingConfig:
    return LoggingConfig(
        enabled=enabled,
        level=level,
        directory="logs",
        filename="jarvis.log",
        max_file_size_mb=1,
        backup_count=2,
        console_enabled=console,
        log_user_commands=False,
        log_sensitive_data=False,
    )


class TestLoggingSetup(unittest.TestCase):
    def tearDown(self) -> None:
        logger = logging.getLogger(LOGGER_NAMESPACE)
        for h in list(logger.handlers):
            logger.removeHandler(h)
            try:
                h.close()
            except OSError:
                pass

    def test_repeated_setup_does_not_duplicate_handlers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs_dir = Path(tmp) / "logs"
            res1 = setup_logging(_log_cfg(console=True), logs_dir=logs_dir)
            res2 = setup_logging(_log_cfg(console=True), logs_dir=logs_dir)
            self.assertTrue(res1.file_logging_active)
            self.assertTrue(res2.file_logging_active)
            logger = logging.getLogger(LOGGER_NAMESPACE)
            self.assertEqual(len(logger.handlers), 2)

            logger.info("Test message")
            for h in list(logger.handlers):
                h.flush()
            content = (logs_dir / "jarvis.log").read_text(encoding="utf-8")
            self.assertEqual(content.count("Test message"), 1)
            self.tearDown()

    def test_disabled_logging_uses_null_handler(self) -> None:
        res = setup_logging(_log_cfg(enabled=False), logs_dir=None)
        self.assertFalse(res.file_logging_active)
        logger = logging.getLogger(LOGGER_NAMESPACE)
        self.assertEqual(len(logger.handlers), 1)
        self.assertIsInstance(logger.handlers[0], logging.NullHandler)

    def test_privacy_redaction_and_sanitization(self) -> None:
        redacted = redact_sensitive_fields({"password": "secret", "user": "ok"})
        self.assertEqual(redacted["password"], "<REDACTED>")
        self.assertEqual(redacted["user"], "ok")
        self.assertEqual(sanitize_log_message("line1\nline2\r\x00"), "line1 line2")


if __name__ == "__main__":
    unittest.main()
