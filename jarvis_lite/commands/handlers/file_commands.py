"""Command handlers routing parsed scoped file search intents through ToolExecutor."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.commands.tool_adapter import execute_tool_request_from_command
from jarvis_lite.tools.contracts import ToolRequest


def _load_payload(parsed: ParsedCommand) -> dict[str, Any]:
    if not parsed.positional_args:
        return {}
    try:
        data = json.loads(parsed.positional_args[0])
        if isinstance(data, dict):
            return data
    except (ValueError, TypeError):
        pass
    return {}


def _is_dry_run(parsed: ParsedCommand) -> bool:
    return "--dry-run" in set(parsed.flags)


def _format_matches_summary(observed: dict[str, Any]) -> list[str]:
    matches = observed.get("matches") or []
    lines: list[str] = []
    for item in matches[:10]:
        idx = item.get("index", "?")
        name = item.get("name", "")
        root_id = item.get("root_id", "")
        rel = item.get("relative_path", "")
        etype = item.get("entry_type", "file")
        size = item.get("size_bytes")
        mod = item.get("modified_at_utc", "")
        sz_str = f", {size} B" if size is not None else ""
        lines.append(f"[{idx}] ({root_id}) {rel or name} [{etype}{sz_str}, mod={mod}]")
    if len(matches) > 10:
        lines.append(f"... ({len(matches) - 10} more match(es); inspect JSON/tool details for full list)")
    return lines


def handle_files_list_roots(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.list_roots",
        arguments={},
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.list_roots", req)
    if res.status == CommandResultStatus.SUCCESS and "roots" in res.data:
        lines = [
            f"{r['root_id']}: {r['approval_state']} ({r['source']}, path={r['resolved_path']})"
            for r in res.data["roots"]
        ]
        return replace(res, message=f"{res.message}\n" + "\n".join(lines))
    return res


def handle_files_find(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k
        in {
            "root",
            "subpath",
            "query",
            "match_mode",
            "extension",
            "file_type",
            "entry_type",
            "min_size_bytes",
            "max_size_bytes",
            "modified_after",
            "modified_before",
            "modified_window",
            "latest",
            "sort_by",
            "max_depth",
            "limit",
            "timeout_seconds",
        }
        and v is not None
    }
    # Pass human size strings cleanly through FileToolService? Tool schema expects integer bytes for min_size_bytes/max_size_bytes
    from jarvis_lite.tools.file_control.errors import FileControlError
    from jarvis_lite.tools.file_control.search_filters import parse_human_size_bytes

    for key in ("min_size_bytes", "max_size_bytes"):
        if key in tool_args and isinstance(tool_args[key], str):
            try:
                tool_args[key] = parse_human_size_bytes(tool_args[key])
            except FileControlError as exc:
                return CommandResult(
                    request_id=context.request.request_id,
                    command_id="files.find",
                    status=CommandResultStatus.INVALID_INPUT,
                    message=exc.message,
                    error_code=exc.error_code,
                )

    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.find",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.find", req)
    if res.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}:
        lines = _format_matches_summary(res.data)
        if lines:
            return replace(res, message=f"{res.message}\n" + "\n".join(lines))
    return res


def handle_files_list_directory(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.list_directory",
        arguments=payload,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.list_directory", req)
    if res.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}:
        lines = _format_matches_summary(res.data)
        if lines:
            return replace(res, message=f"{res.message}\n" + "\n".join(lines))
    return res


def handle_files_find_latest(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.find_latest",
        arguments=payload,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.find_latest", req)
    if res.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}:
        lines = _format_matches_summary(res.data)
        if lines:
            return replace(res, message=f"{res.message}\n" + "\n".join(lines))
    return res


def handle_files_get_metadata(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.get_metadata",
        arguments=payload,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.get_metadata", req)
    if res.status == CommandResultStatus.SUCCESS and isinstance(res.data.get("item"), dict):
        item = res.data["item"]
        detail = f"{item.get('entry_type')} '{item.get('name')}' size={item.get('size_bytes')} mod={item.get('modified_at_utc')}"
        return replace(res, message=f"{res.message}\n{detail}")
    return res


def handle_files_search_status(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.search_status",
        arguments={},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "files.search_status", req)


def handle_files_clear_context(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.clear_search_context",
        arguments={},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "files.clear_search_context", req)


def handle_files_blocked_path(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    msg = parsed.positional_args[0] if parsed.positional_args else "Path is outside approved search roots."
    return CommandResult(
        request_id=context.request.request_id,
        command_id="files.blocked",
        status=CommandResultStatus.FAILED,
        message=msg,
        error_code="PATH_OUTSIDE_APPROVED_ROOTS",
    )


def handle_files_compound(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    msg = parsed.positional_args[0] if parsed.positional_args else "Compound file operation is unsupported."
    return CommandResult(
        request_id=context.request.request_id,
        command_id="files.compound",
        status=CommandResultStatus.INVALID_INPUT,
        message=msg,
        error_code="UNSUPPORTED_COMPOUND_COMMAND",
    )
