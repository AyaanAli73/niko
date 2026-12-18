"""Session-local command handlers: session info, clear, and exit."""

from __future__ import annotations

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)


def handle_session(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    summary = context.session_manager.get_summary()
    msg = (
        f"Session {summary['session_id'][:8]}... | "
        f"Started: {summary['created_at']} | "
        f"Duration: {summary['duration_seconds']}s | "
        f"Commands: {summary['total_commands']} "
        f"(Success: {summary['success_count']}, Other: {summary['failed_count']})"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="session.info",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data=summary,
    )


def handle_clear(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    return CommandResult(
        request_id=context.request.request_id,
        command_id="session.clear",
        status=CommandResultStatus.SUCCESS,
        message="Terminal cleared.",
        presentation_action="clear_screen",
    )


def handle_exit(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    cfg = context.config_manager.get_config()
    addr = cfg.voice.address_user_as or "sir"
    lang = cfg.application.language
    context.session_manager.request_exit()

    if lang == "hindi":
        msg = f"अलविदा {addr}। JARVIS Lite बंद हो रहा है।"
    elif lang == "hinglish":
        msg = f"Goodbye {addr}. JARVIS Lite band ho raha hai."
    else:
        msg = f"Goodbye {addr}. JARVIS Lite is shutting down."

    return CommandResult(
        request_id=context.request.request_id,
        command_id="session.exit",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        presentation_action="exit_session",
    )
