"""Synchronous command executor with timing, error isolation, and safe logging."""

from __future__ import annotations

import time

from jarvis_lite.commands.errors import CommandValidationError
from jarvis_lite.commands.models import (
    CommandContext,
    CommandDefinition,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.commands.validator import validate_command_execution


class CommandExecutor:
    """Executes validated command definitions and returns structured CommandResults."""

    def execute(
        self,
        definition: CommandDefinition,
        parsed: ParsedCommand,
        context: CommandContext,
    ) -> CommandResult:
        start = time.perf_counter()

        if context.cancellation_token.is_set():
            return CommandResult(
                request_id=context.request.request_id,
                command_id=definition.command_id,
                status=CommandResultStatus.CANCELLED,
                message="Command execution cancelled.",
                error_code="CANCELLED",
                duration_ms=0.0,
            )

        try:
            validate_command_execution(
                definition,
                parsed,
                input_source=context.request.input_source,
            )
        except CommandValidationError as exc:
            elapsed = round((time.perf_counter() - start) * 1000.0, 2)
            context.logger.info(
                "command=%s status=INVALID_INPUT code=%s duration_ms=%s",
                definition.command_id,
                exc.error_code,
                elapsed,
            )
            return CommandResult(
                request_id=context.request.request_id,
                command_id=definition.command_id,
                status=CommandResultStatus.INVALID_INPUT,
                message=str(exc),
                error_code=exc.error_code,
                duration_ms=elapsed,
            )

        assert definition.handler is not None
        try:
            result = definition.handler(context, parsed)
            elapsed = round((time.perf_counter() - start) * 1000.0, 2)
            final = CommandResult(
                request_id=result.request_id or context.request.request_id,
                command_id=result.command_id or definition.command_id,
                status=result.status,
                message=result.message,
                data=result.data,
                warnings=result.warnings,
                error_code=result.error_code,
                duration_ms=elapsed,
                presentation_action=result.presentation_action,
            )
            context.logger.info(
                "command=%s status=%s duration_ms=%s",
                final.command_id,
                final.status.value,
                final.duration_ms,
            )
            return final
        except Exception as exc:  # noqa: BLE001
            elapsed = round((time.perf_counter() - start) * 1000.0, 2)
            context.logger.error(
                "command=%s status=FAILED error=%s duration_ms=%s",
                definition.command_id,
                type(exc).__name__,
                elapsed,
            )
            return CommandResult(
                request_id=context.request.request_id,
                command_id=definition.command_id,
                status=CommandResultStatus.FAILED,
                message=f"Command '{definition.display_name}' failed: {exc}",
                error_code="HANDLER_EXCEPTION",
                duration_ms=elapsed,
            )
