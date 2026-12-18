"""Command handlers for Part 3.2 Google and YouTube search, context inspection, and repeat."""

from __future__ import annotations

from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.commands.tool_adapter import execute_tool_request_from_command
from jarvis_lite.tools.browser_control.search.providers import (
    GOOGLE_PROVIDER,
    YOUTUBE_PROVIDER,
)
from jarvis_lite.tools.contracts import ToolRequest


def handle_search_execute(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Execute Google, YouTube, or default-provider search through ToolExecutor."""
    flags = set(parsed.flags)
    dry_run = "--dry-run" in flags
    mode = "default" if "--default" in flags else "managed"
    args = list(parsed.positional_args)
    if len(args) < 2:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="browser.search",
            status=CommandResultStatus.INVALID_INPUT,
            message="Sir, aap kya search karna chahte hain?",
            error_code="SEARCH_QUERY_MISSING",
        )

    provider_arg = args[0].strip().lower()
    query_text = args[1]

    if not provider_arg or provider_arg == "default":
        cfg = context.config_manager.get_config()
        provider_arg = str(cfg.search.default_provider).lower()

    if provider_arg == "google":
        tool_id = "browser.search_google"
        req_args: dict[str, Any] = {"query": query_text, "browser_mode": mode}
    elif provider_arg == "youtube":
        tool_id = "browser.search_youtube"
        req_args = {"query": query_text, "browser_mode": mode}
    else:
        tool_id = "browser.search"
        req_args = {"provider": provider_arg, "query": query_text, "browser_mode": mode}

    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id=tool_id,
        arguments=req_args,
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, "browser.search", req)


def handle_search_missing_query(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    prov = parsed.positional_args[0] if parsed.positional_args else ""
    msg = (
        parsed.positional_args[1]
        if len(parsed.positional_args) > 1 and parsed.positional_args[1]
        else (f"Sir, {prov.title()} par kya search karna hai?" if prov else "Sir, aap kya search karna chahte hain?")
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="browser.search",
        status=CommandResultStatus.INVALID_INPUT,
        message=msg,
        data={"provider": prov or None, "expected_providers": [GOOGLE_PROVIDER.provider_id, YOUTUBE_PROVIDER.provider_id]},
        error_code="SEARCH_QUERY_MISSING",
    )


def handle_search_compound(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    msg = (
        parsed.positional_args[0]
        if parsed.positional_args and parsed.positional_args[0]
        else "Unsupported compound search action. Search result selection is not implemented yet (Part 3.3+)."
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="browser.search",
        status=CommandResultStatus.INVALID_INPUT,
        message=msg,
        error_code="UNSUPPORTED_COMPOUND_COMMAND",
    )


def handle_search_status(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    prov_filter = parsed.positional_args[0].lower() if parsed.positional_args else None
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.search_status",
        arguments={"provider": prov_filter} if prov_filter else {},
    )
    res = execute_tool_request_from_command(context, "browser.search_status", req)
    if res.status == CommandResultStatus.SUCCESS:
        if prov_filter:
            per_prov = (res.data or {}).get("last_per_provider", {})
            entry = per_prov.get(prov_filter) if isinstance(per_prov, dict) else None
            if entry:
                res = CommandResult(
                    request_id=res.request_id,
                    command_id=res.command_id,
                    status=res.status,
                    message=f"Sir, last verified {prov_filter.title()} search '{entry['query']}' thi.",
                    data=res.data,
                )
            else:
                res = CommandResult(
                    request_id=res.request_id,
                    command_id=res.command_id,
                    status=res.status,
                    message=f"Sir, current session mein {prov_filter.title()} par koi verified search available nahi hai.",
                    data=res.data,
                )
    return res


def handle_search_repeat(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    flags = set(parsed.flags)
    dry_run = "--dry-run" in flags
    mode_arg = "default" if "--default" in flags else None
    args: dict[str, Any] = {}
    if mode_arg:
        args["browser_mode"] = mode_arg
    if parsed.positional_args and parsed.positional_args[0] in {"google", "youtube"}:
        args["provider"] = parsed.positional_args[0]
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.repeat_search",
        arguments=args,
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, "browser.repeat_search", req)


def handle_search_clear(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.clear_search_context",
        arguments={},
    )
    return execute_tool_request_from_command(context, "browser.clear_search_context", req)
