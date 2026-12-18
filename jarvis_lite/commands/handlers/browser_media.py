"""Command handlers routing typed/voice browser media commands through ToolExecutor."""

from __future__ import annotations

from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.commands.tool_adapter import execute_tool_request_from_command
from jarvis_lite.tools.contracts import ToolRequest


def _run_bm(context: CommandContext, parsed: ParsedCommand, tool_id: str, arguments: dict[str, Any] | None = None) -> CommandResult:
    dry_run = "--dry-run" in set(parsed.flags)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id=tool_id,
        arguments=arguments or {},
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, tool_id, req)


def handle_browser_media_status(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_bm(context, parsed, "browser.media_status")


def handle_browser_media_play(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_bm(context, parsed, "browser.media_play")


def handle_browser_media_pause(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_bm(context, parsed, "browser.media_pause")


def handle_browser_media_resume(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_bm(context, parsed, "browser.media_resume")


def handle_browser_media_toggle(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_bm(context, parsed, "browser.media_toggle")


def handle_browser_media_enter_fullscreen(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_bm(context, parsed, "browser.media_enter_fullscreen")


def handle_browser_media_exit_fullscreen(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_bm(context, parsed, "browser.media_exit_fullscreen")


def handle_browser_media_mute(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_bm(context, parsed, "browser.media_mute")


def handle_browser_media_unmute(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_bm(context, parsed, "browser.media_unmute")


def handle_browser_media_set_volume(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    if not parsed.positional_args:
        return CommandResult(
            status=CommandResultStatus.INVALID_INPUT,
            command_id="browser.media_set_volume",
            message="Provide a player volume percentage between 0 and 100.",
            error_code="MEDIA_VOLUME_INVALID",
        )
    try:
        pct = int(parsed.positional_args[0])
    except ValueError:
        return CommandResult(
            status=CommandResultStatus.INVALID_INPUT,
            command_id="browser.media_set_volume",
            message=f"Invalid player volume value '{parsed.positional_args[0]}'.",
            error_code="MEDIA_VOLUME_INVALID",
        )
    return _run_bm(context, parsed, "browser.media_set_volume", {"percent": pct})


def handle_browser_media_seek_relative(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    if not parsed.positional_args:
        return CommandResult(
            status=CommandResultStatus.INVALID_INPUT,
            command_id="browser.media_seek_relative",
            message="Provide seek offset seconds (e.g., 10 or -10).",
            error_code="MEDIA_SEEK_INVALID",
        )
    try:
        offset = float(parsed.positional_args[0])
    except ValueError:
        return CommandResult(
            status=CommandResultStatus.INVALID_INPUT,
            command_id="browser.media_seek_relative",
            message=f"Invalid seek offset '{parsed.positional_args[0]}'.",
            error_code="MEDIA_SEEK_INVALID",
        )
    return _run_bm(context, parsed, "browser.media_seek_relative", {"offset_seconds": offset})


def handle_browser_media_seek_to(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    if not parsed.positional_args:
        return CommandResult(
            status=CommandResultStatus.INVALID_INPUT,
            command_id="browser.media_seek_to",
            message="Provide seek timestamp in seconds (e.g., 30).",
            error_code="MEDIA_SEEK_INVALID",
        )
    try:
        pos = float(parsed.positional_args[0])
    except ValueError:
        return CommandResult(
            status=CommandResultStatus.INVALID_INPUT,
            command_id="browser.media_seek_to",
            message=f"Invalid seek timestamp '{parsed.positional_args[0]}'.",
            error_code="MEDIA_SEEK_INVALID",
        )
    return _run_bm(context, parsed, "browser.media_seek_to", {"position_seconds": pos})


def handle_browser_media_set_speed(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    if not parsed.positional_args:
        return CommandResult(
            status=CommandResultStatus.INVALID_INPUT,
            command_id="browser.media_set_speed",
            message="Provide playback speed between 0.5 and 2.0.",
            error_code="MEDIA_SPEED_INVALID",
        )
    try:
        rate = float(parsed.positional_args[0])
    except ValueError:
        return CommandResult(
            status=CommandResultStatus.INVALID_INPUT,
            command_id="browser.media_set_speed",
            message=f"Invalid playback speed '{parsed.positional_args[0]}'.",
            error_code="MEDIA_SPEED_INVALID",
        )
    return _run_bm(context, parsed, "browser.media_set_speed", {"rate": rate})
