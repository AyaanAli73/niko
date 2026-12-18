"""Typed data contracts for the JARVIS Lite command processing pipeline."""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable


class InputSource(str, Enum):
    CLI_INTERACTIVE = "CLI_INTERACTIVE"
    CLI_ONESHOT = "CLI_ONESHOT"
    VOICE = "VOICE"
    DESKTOP_GUI = "DESKTOP_GUI"
    INTERNAL_WORKFLOW = "INTERNAL_WORKFLOW"


class CommandCategory(str, Enum):
    GENERAL = "GENERAL"
    SYSTEM_INFORMATION = "SYSTEM_INFORMATION"
    CONFIGURATION = "CONFIGURATION"
    DIAGNOSTICS = "DIAGNOSTICS"
    SESSION = "SESSION"
    FUTURE_AUTOMATION = "FUTURE_AUTOMATION"
    FUTURE_BROWSER = "FUTURE_BROWSER"
    FUTURE_AI = "FUTURE_AI"
    FUTURE_VOICE = "FUTURE_VOICE"


class RiskLevel(str, Enum):
    READ_ONLY = "READ_ONLY"
    SESSION_ONLY = "SESSION_ONLY"
    LOCAL_WRITE = "LOCAL_WRITE"
    SYSTEM_CHANGE = "SYSTEM_CHANGE"
    SENSITIVE = "SENSITIVE"


class CommandAvailability(str, Enum):
    AVAILABLE = "AVAILABLE"
    DISABLED = "DISABLED"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


class CommandResultStatus(str, Enum):
    SUCCESS = "SUCCESS"
    WARNING = "WARNING"
    INVALID_INPUT = "INVALID_INPUT"
    UNKNOWN_COMMAND = "UNKNOWN_COMMAND"
    NOT_AVAILABLE = "NOT_AVAILABLE"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"
    REQUIRES_CONFIRMATION = "REQUIRES_CONFIRMATION"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class RoutingStatus(str, Enum):
    MATCHED = "MATCHED"
    AMBIGUOUS = "AMBIGUOUS"
    UNKNOWN = "UNKNOWN"
    INVALID = "INVALID"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class CommandRequest:
    """Incoming command request metadata and text."""

    original_text: str
    normalized_text: str = ""
    input_source: InputSource = InputSource.CLI_INTERACTIVE
    session_id: str = ""
    locale: str = "hinglish"
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CommandDefinition:
    """Registered command metadata, aliases, schema, and handler."""

    command_id: str
    display_name: str
    description: str
    category: CommandCategory
    aliases: tuple[str, ...]
    handler: Callable[[CommandContext, ParsedCommand], CommandResult] | None
    availability: CommandAvailability = CommandAvailability.AVAILABLE
    risk_level: RiskLevel = RiskLevel.READ_ONLY
    allowed_flags: tuple[str, ...] = ()
    max_positional_args: int = 0
    examples: tuple[str, ...] = ()
    introduced_in_phase: str = "Phase 01 (Part 1.4)"
    unavailable_reason: str | None = None


@dataclass(frozen=True)
class ParsedCommand:
    """Result of parsing normalized input into phrase, flags, and positional args."""

    raw_text: str
    normalized_text: str
    matched_phrase: str = ""
    positional_args: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    is_negated: bool = False
    is_compound: bool = False


@dataclass(frozen=True)
class RoutingResult:
    """Result of routing a parsed command against the CommandRegistry."""

    status: RoutingStatus
    definition: CommandDefinition | None = None
    parsed: ParsedCommand | None = None
    suggestions: tuple[str, ...] = ()
    message: str = ""
    error_code: str | None = None


@dataclass(frozen=True)
class CommandResult:
    """Structured JSON-serializable result returned by command execution."""

    request_id: str
    command_id: str | None
    status: CommandResultStatus
    message: str
    data: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    duration_ms: float | None = None
    presentation_action: str | None = None  # e.g., "clear_screen", "exit_session"

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["status"] = self.status.value
        return payload

    def to_json_envelope(self, schema_version: int = 1) -> dict[str, Any]:
        return {
            "schema_version": schema_version,
            "command_id": self.command_id,
            "status": self.status.value,
            "message": self.message,
            "data": self.data,
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "duration_ms": self.duration_ms,
        }


@dataclass
class CommandContext:
    """Execution context passed to command handlers."""

    request: CommandRequest
    config_manager: Any
    session_manager: Any
    registry: Any
    logger: logging.Logger
    cancellation_token: threading.Event = field(default_factory=threading.Event)
    services: dict[str, Any] = field(default_factory=dict)
