"""Pre-execution command validation layer."""

from __future__ import annotations

from jarvis_lite.commands.errors import CommandValidationError
from jarvis_lite.commands.models import (
    CommandAvailability,
    CommandDefinition,
    InputSource,
    ParsedCommand,
    RiskLevel,
)


def validate_command_execution(
    definition: CommandDefinition,
    parsed: ParsedCommand,
    *,
    input_source: InputSource,
) -> None:
    """Validate availability, flags, positional args, and safety boundaries before execution."""
    if definition.availability != CommandAvailability.AVAILABLE:
        raise CommandValidationError(
            definition.unavailable_reason
            or f"Command '{definition.command_id}' is not available.",
            error_code="NOT_AVAILABLE",
        )

    if definition.handler is None:
        raise CommandValidationError(
            f"Command '{definition.command_id}' has no executable handler.",
            error_code="MISSING_HANDLER",
        )

    # Reject higher-risk commands in Phase 01 (no permission engine yet)
    if definition.risk_level in {
        RiskLevel.LOCAL_WRITE,
        RiskLevel.SYSTEM_CHANGE,
        RiskLevel.SENSITIVE,
    }:
        raise CommandValidationError(
            f"Command '{definition.command_id}' requires the Phase 10 permission engine.",
            error_code="PERMISSION_REQUIRED",
        )

    # Reject session-only 'clear' in one-shot mode
    if (
        definition.command_id == "session.clear"
        and input_source == InputSource.CLI_ONESHOT
    ):
        raise CommandValidationError(
            "The 'clear' command is only available in interactive shell mode.",
            error_code="INTERACTIVE_ONLY",
        )

    # Validate flags
    allowed_flags = set(definition.allowed_flags)
    for flag in parsed.flags:
        if flag not in allowed_flags:
            raise CommandValidationError(
                f"Unsupported flag '{flag}' for '{definition.command_id}'.",
                error_code="UNSUPPORTED_FLAG",
            )

    # Validate positional arg count
    if len(parsed.positional_args) > definition.max_positional_args:
        raise CommandValidationError(
            f"Too many arguments for '{definition.command_id}' "
            f"(expected at most {definition.max_positional_args}, got {len(parsed.positional_args)}).",
            error_code="TOO_MANY_ARGUMENTS",
        )
