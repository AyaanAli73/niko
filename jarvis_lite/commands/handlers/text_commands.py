"""Command handlers routing Phase 04 Part 4.3 safe text editing and Unicode GUI typing."""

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

_PENDING_TEXT_REPLACEMENT_KEY = "pending_text_replacement_confirmation"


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


def _format_text_edit_message(res: CommandResult) -> str:
    data = res.data or {}
    outcome = data.get("text_outcome", "")
    rel = data.get("relative_path") or ""
    if res.status == CommandResultStatus.SUCCESS:
        if outcome == "TEXT_CREATED_VERIFIED":
            return f"Bilkul sir, {rel} file content ke saath safely create ho gayi hai.\n{res.message}"
        if outcome == "TEXT_INITIALIZED_VERIFIED":
            return f"Sir, {rel} mein text likh diya gaya hai.\n{res.message}"
        if outcome == "TEXT_EDIT_VERIFIED":
            return f"Bilkul sir, {rel} mein edit backup ke saath safely complete ho gaya hai.\n{res.message}"
        if outcome == "TEXT_WRITE_SUBMITTED_UNVERIFIED":
            return f"Sir, write submit ho gaya tha, lekin final readback verify nahi hua.\n{res.message}"
    if res.error_code == "FILE_NOT_EMPTY":
        return f"Sir, '{rel}' pehle se non-empty hai; maine bina explicit authorization ke overwrite nahi kiya. Aap append ya replace use kar sakte hain."
    if res.error_code == "TEXT_READ_PERMISSION_DENIED":
        return f"Sir, is folder se text content read karne ki permission approved nahi hai.\n{res.message}"
    if res.error_code in {"TEXT_WRITE_PERMISSION_DENIED", "TEXT_REPLACEMENT_PERMISSION_DENIED"}:
        return f"Sir, is folder mein content write/replace karne ki permission approved nahi hai.\n{res.message}"
    if res.error_code in {"TEXT_CONTENT_CONFLICT", "TEXT_CONTENT_VERSION_STALE"}:
        return f"Sir, yeh file pichli baar dekhne ke baad change ho chuki hai; maine edit cancel kar diya.\n{res.message}"
    return res.message


def handle_files_read_text_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {k: v for k, v in payload.items() if k in {"root", "relative_path", "index", "snapshot_id", "encoding", "max_characters"} and v is not None}
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.read_text",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.read_text", req)
    if res.status == CommandResultStatus.SUCCESS and isinstance(res.data, dict) and "content" in res.data:
        preview = str(res.data["content"])
        if len(preview) > 500:
            preview = preview[:500] + "\n... [truncated]"
        return replace(res, message=f"{res.message}\n---\n{preview}")
    return replace(res, message=_format_text_edit_message(res))


def handle_files_create_text_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {k: v for k, v in payload.items() if k in {"root", "name", "relative_parent", "text", "encoding"} and v is not None}
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.create_text",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.create_text", req)
    return replace(res, message=_format_text_edit_message(res))


def handle_files_initialize_text_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {k: v for k, v in payload.items() if k in {"root", "relative_path", "index", "snapshot_id", "text", "expected_version_id"} and v is not None}
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.initialize_text",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.initialize_text", req)
    return replace(res, message=_format_text_edit_message(res))


def handle_files_append_text_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {k: v for k, v in payload.items() if k in {"root", "relative_path", "index", "snapshot_id", "text", "append_newline", "expected_version_id"} and v is not None}
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.append_text",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.append_text", req)
    return replace(res, message=_format_text_edit_message(res))


def handle_files_replace_text_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k in {"root", "relative_path", "index", "snapshot_id", "old_text", "new_text", "occurrence", "occurrence_index", "expected_version_id"}
        and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.replace_text",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.replace_text", req)
    if res.status == CommandResultStatus.REQUIRES_CONFIRMATION:
        context.services[_PENDING_TEXT_REPLACEMENT_KEY] = {
            "tool_id": "files.replace_text",
            "arguments": tool_args,
            "confirmation_reference": res.data.get("confirmation_reference"),
        }
    return replace(res, message=_format_text_edit_message(res))


def handle_files_replace_content_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k in {"root", "relative_path", "index", "snapshot_id", "text", "expected_version_id"}
        and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.replace_content",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.replace_content", req)
    if res.status == CommandResultStatus.REQUIRES_CONFIRMATION:
        context.services[_PENDING_TEXT_REPLACEMENT_KEY] = {
            "tool_id": "files.replace_content",
            "arguments": tool_args,
            "confirmation_reference": res.data.get("confirmation_reference"),
        }
    return replace(res, message=_format_text_edit_message(res))


def handle_files_replace_confirm_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    pending = context.services.get(_PENDING_TEXT_REPLACEMENT_KEY)
    if not isinstance(pending, dict) or not pending.get("confirmation_reference"):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="files.replace_confirm",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No pending text replacement confirmation in the current session.",
            error_code="CONFIRMATION_INVALID",
        )
    tool_id = str(pending["tool_id"])
    args = dict(pending["arguments"])
    conf_ref = str(pending["confirmation_reference"])
    context.services.pop(_PENDING_TEXT_REPLACEMENT_KEY, None)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id=tool_id,
        arguments=args,
        confirmation_reference=conf_ref,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, tool_id, req)
    return replace(res, message=_format_text_edit_message(res))


def handle_files_preview_edit_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.preview_edit",
        arguments=payload,
        dry_run=True,
    )
    return execute_tool_request_from_command(context, "files.preview_edit", req)


def handle_files_last_edit_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.last_edit",
        arguments={},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "files.last_edit", req)


def handle_text_type_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k
        in {
            "target",
            "text",
            "use_clipboard_fallback",
            "allow_replace_selection",
            "allow_readback_verification",
            "typing_delay_ms",
            "timeout_seconds",
        }
        and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="text.type",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "text.type", req)


def handle_text_inspect_target_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="text.inspect_target",
        arguments={"target": str(payload.get("target") or "")},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "text.inspect_target", req)
