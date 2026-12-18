"""Command handlers for browser failure inspection, reinspection, recovery, and video result playback."""

from __future__ import annotations

from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    ParsedCommand,
)
from jarvis_lite.commands.tool_adapter import execute_tool_request_from_command
from jarvis_lite.tools.contracts import ToolRequest

_ORDINAL_MAP = {
    "first": 1,
    "1st": 1,
    "pehla": 1,
    "second": 2,
    "2nd": 2,
    "dusra": 2,
    "third": 3,
    "3rd": 3,
    "teesra": 3,
}


def _parse_index_arg(args: tuple[str, ...]) -> int:
    for tok in args:
        low = tok.strip().lower()
        if low in _ORDINAL_MAP:
            return _ORDINAL_MAP[low]
        if tok.strip().lstrip("-").isdigit():
            return int(tok.strip())
    return 1


def _run(
    context: CommandContext,
    parsed: ParsedCommand,
    tool_id: str,
    arguments: dict[str, Any] | None = None,
    *,
    confirmation_reference: str | None = None,
) -> CommandResult:
    dry_run = "--dry-run" in set(parsed.flags)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id=tool_id,
        arguments=arguments or {},
        dry_run=dry_run,
        confirmation_reference=confirmation_reference,
    )
    return execute_tool_request_from_command(context, tool_id, req)


def handle_browser_failure_status(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run(context, parsed, "browser.failure_status")


def handle_browser_recovery_status(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run(context, parsed, "browser.recovery_status")


def handle_browser_recovery_reinspect(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run(context, parsed, "browser.recovery_reinspect")


def handle_browser_recovery_clear_context(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run(context, parsed, "browser.recovery_clear_context")


def handle_browser_recovery_restart(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run(context, parsed, "browser.recovery_restart_session", {"confirmed": False})


def handle_browser_recovery_restart_confirm(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run(
        context,
        parsed,
        "browser.recovery_restart_session",
        {"confirmed": True},
        confirmation_reference="user_cli_browser_restart_confirmed",
    )


def handle_browser_inspect_results(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run(context, parsed, "browser.inspect_results")


def handle_browser_open_video_result(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    idx = _parse_index_arg(parsed.positional_args)
    return _run(context, parsed, "browser.open_video_result", {"index": idx})


def handle_browser_play_result(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    idx = _parse_index_arg(parsed.positional_args)
    return _run(context, parsed, "browser.play_result", {"index": idx})
