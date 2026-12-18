"""Command handlers routing Part 4.5 EN/HI/Hinglish workflow commands through ToolExecutor."""

from __future__ import annotations

import json
from typing import Any

from jarvis_lite.commands.models import CommandContext, CommandResult, ParsedCommand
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


def handle_workflows_list_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(request_id=context.request.request_id, tool_id="workflows.list", arguments={}, dry_run=_is_dry_run(parsed))
    return execute_tool_request_from_command(context, "workflows.list", req)


def handle_workflows_inspect_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="workflows.inspect",
        arguments={"workflow_id": str(payload.get("workflow_id") or "python_project_setup")},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "workflows.inspect", req)


def handle_workflows_preview_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    args = {k: v for k, v in payload.items() if k in {"workflow_id", "parameters"} and v is not None}
    req = ToolRequest(request_id=context.request.request_id, tool_id="workflows.preview", arguments=args, dry_run=True)
    return execute_tool_request_from_command(context, "workflows.preview", req)


def handle_workflows_run_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    args = {
        k: v
        for k, v in payload.items()
        if k in {"workflow_id", "parameters", "plan_id"} and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="workflows.run",
        arguments=args,
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "workflows.run", req)


def handle_workflows_status_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="workflows.status",
        arguments={"run": str(payload.get("run") or "last")},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "workflows.status", req)


def handle_workflows_history_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    args = {"limit": int(payload["limit"])} if "limit" in payload else {}
    req = ToolRequest(request_id=context.request.request_id, tool_id="workflows.history", arguments=args, dry_run=_is_dry_run(parsed))
    return execute_tool_request_from_command(context, "workflows.history", req)


def handle_workflows_resume_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    args = {
        k: v
        for k, v in payload.items()
        if k in {"run_id", "confirmation_reference", "step_confirmation_reference"} and v is not None
    }
    req = ToolRequest(request_id=context.request.request_id, tool_id="workflows.resume", arguments=args, dry_run=_is_dry_run(parsed))
    return execute_tool_request_from_command(context, "workflows.resume", req)


def handle_workflows_preview_undo_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="workflows.preview_undo",
        arguments={"run": str(payload.get("run") or "last")},
        dry_run=True,
    )
    return execute_tool_request_from_command(context, "workflows.preview_undo", req)


def handle_workflows_execute_undo_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    args = {k: v for k, v in payload.items() if k in {"run", "undo_id"} and v is not None}
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="workflows.execute_undo",
        arguments=args,
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "workflows.execute_undo", req)
