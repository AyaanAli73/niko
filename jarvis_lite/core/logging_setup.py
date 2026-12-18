"""Privacy-conscious rotating logging setup for JARVIS Lite."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import LoggingConfig

LOGGER_NAMESPACE = "jarvis_lite"
LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_SENSITIVE_KEYS = {
    "password",
    "token",
    "api_key",
    "secret",
    "cookie",
    "authorization",
    "session_id",
}
_CONTROL_CHARS_RE = re.compile(r"[\r\n\x00-\x1f\x7f]+")


def sanitize_log_message(message: str) -> str:
    """Strip control characters and line breaks to reduce log injection risks."""
    return _CONTROL_CHARS_RE.sub(" ", str(message)).strip()


def redact_sensitive_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of payload with known sensitive keys redacted."""
    redacted: dict[str, Any] = {}
    for k, v in payload.items():
        if str(k).lower() in _SENSITIVE_KEYS:
            redacted[k] = "<REDACTED>"
        elif isinstance(v, dict):
            redacted[k] = redact_sensitive_fields(v)
        else:
            redacted[k] = v
    return redacted


@dataclass(frozen=True)
class LoggingSetupResult:
    """Outcome of logging initialization."""

    logger_name: str
    level: str
    file_logging_active: bool
    log_file_path: Path | None
    warnings: list[str]


def setup_logging(
    config: LoggingConfig,
    logs_dir: Path | None = None,
) -> LoggingSetupResult:
    """Configure the jarvis_lite logger safely and idempotently."""
    logger = logging.getLogger(LOGGER_NAMESPACE)
    level_value = getattr(logging, config.level.upper(), logging.INFO)
    logger.setLevel(level_value)
    logger.propagate = False

    # Close and clear existing handlers so repeated calls never duplicate output
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.close()
        except OSError:
            pass

    warnings: list[str] = []
    formatter = logging.Formatter(fmt=LOG_FORMAT, datefmt=DATE_FORMAT)

    if not config.enabled:
        logger.addHandler(logging.NullHandler())
        return LoggingSetupResult(
            logger_name=LOGGER_NAMESPACE,
            level=config.level.upper(),
            file_logging_active=False,
            log_file_path=None,
            warnings=warnings,
        )

    file_active = False
    log_path: Path | None = None

    if logs_dir is not None:
        try:
            logs_dir.mkdir(parents=True, exist_ok=True)
            log_path = logs_dir / config.filename
            file_handler = RotatingFileHandler(
                filename=log_path,
                maxBytes=config.max_file_size_mb * 1024 * 1024,
                backupCount=config.backup_count,
                encoding="utf-8",
            )
            file_handler.setLevel(level_value)
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
            file_active = True
        except OSError as exc:
            warnings.append(
                f"File logging unavailable ({exc}); falling back to console logging."
            )
            log_path = None

    if config.console_enabled or not file_active:
        stream_handler = logging.StreamHandler()
        stream_handler.setLevel(level_value)
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

    return LoggingSetupResult(
        logger_name=LOGGER_NAMESPACE,
        level=config.level.upper(),
        file_logging_active=file_active,
        log_file_path=log_path,
        warnings=warnings,
    )
