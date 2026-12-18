"""Command handlers routing Phase 04 Part 4.2 file creation and rename commands through ToolExecutor."""

from __future__ import annotations

import json
import os
from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.commands.tool_adapter import execute_tool_request_from_command
from jarvis_lite.tools.contracts import ToolRequest

_PENDING_MUTATION_KEY = "pending_file_mutation_confirmation"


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


def _format_mutation_message(res: CommandResult, op_type: str) -> str:
    data = res.data or {}
    outcome = data.get("mutation_outcome", "")
    err = res.error_code
    rel = data.get("relative_path") or ""
    leaf = os.path.basename(rel) if rel else ""

    if res.status == CommandResultStatus.SUCCESS:
        if outcome == "FOLDER_CREATED_VERIFIED":
            return f"Bilkul sir, {leaf} folder create ho gaya hai.\n{res.message}"
        if outcome == "FILE_CREATED_VERIFIED":
            return f"Sir, {leaf} naam ki empty text file create ho gayi hai.\n{res.message}"
        if outcome in {"FILE_RENAMED_VERIFIED", "FOLDER_RENAMED_VERIFIED"}:
            src = data.get("source_relative_path") or ""
            return f"Sir, {os.path.basename(src) or src} ka naam {leaf} kar diya hai.\n{res.message}"
        if outcome in {"MUTATION_SUBMITTED_UNVERIFIED", "PARTIAL_EXECUTION"}:
            return f"Sir, operation submit ho gaya tha, lekin final filesystem state verify nahi payi.\n{res.message}"

    if res.status == CommandResultStatus.REQUIRES_CONFIRMATION:
        return res.message
    if err in {"DESTINATION_ALREADY_EXISTS", "DESTINATION_COLLISION"}:
        return f"Sir, is naam ki entry pehle se available hai. Maine use overwrite nahi kiya.\n{res.message}"
    if err == "FILE_WRITE_PERMISSION_DENIED":
        return f"Sir, is folder ke liye write permission approved nahi hai.\n{res.message}"
    if err in {"INVALID_FILENAME", "RESERVED_FILENAME", "UNSUPPORTED_FILE_EXTENSION"}:
        return f"Sir, requested filename Windows ke naming rules ke according valid nahi hai.\n{res.message}"
    if err in {"FILE_REFERENCE_STALE", "SOURCE_IDENTITY_CHANGED", "PARENT_IDENTITY_CHANGED"}:
        return f"Sir, selected file change ho gayi ho sakti hai. Maine rename execute nahi kiya.\n{res.message}"
    return res.message


def handle_files_create_folder(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    missing = payload.pop("__missing_info__", None)
    if missing or not payload.get("name") or (not payload.get("root") and not payload.get("path")):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="files.create_folder",
            status=CommandResultStatus.INVALID_INPUT,
            message=missing or "Sir, kis approved root mein aur kis naam ka folder create karna hai?",
            error_code="INVALID_FILENAME",
        )
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.create_folder",
        arguments=payload,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.create_folder", req)
    from dataclasses import replace

    return replace(res, message=_format_mutation_message(res, "create_folder"))


def handle_files_create_file(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    missing = payload.pop("__missing_info__", None)
    if missing:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="files.create_file",
            status=CommandResultStatus.INVALID_INPUT,
            message=missing,
            error_code="PATH_OUTSIDE_APPROVED_ROOT",
        )

    # Resolve root if user wrote "create main.py in Projects" without specifying root
    if not payload.get("root") and payload.get("relative_parent"):
        files_svc = context.services.get("files")
        if files_svc is not None:
            roots = [r for r in files_svc.search_service.root_registry.list_roots() if r.is_searchable and r.resolved_path]
            matches = [
                r.root_id
                for r in roots
                if (r.resolved_path / str(payload["relative_parent"])).is_dir()
            ]
            if len(matches) == 1:
                payload["root"] = matches[0]
            elif len(matches) > 1:
                return CommandResult(
                    request_id=context.request.request_id,
                    command_id="files.create_file",
                    status=CommandResultStatus.INVALID_INPUT,
                    message=f"Multiple approved roots have '{payload['relative_parent']}': {', '.join(matches)}. Please specify the root.",
                    error_code="MUTATION_AMBIGUOUS",
                )
            else:
                return CommandResult(
                    request_id=context.request.request_id,
                    command_id="files.create_file",
                    status=CommandResultStatus.NOT_AVAILABLE,
                    message=f"Subdirectory '{payload['relative_parent']}' was not found inside any approved root.",
                    error_code="PARENT_DIRECTORY_NOT_FOUND",
                )

    if not payload.get("root") and not payload.get("path"):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="files.create_file",
            status=CommandResultStatus.INVALID_INPUT,
            message="Sir, kis approved root (Desktop/Documents/Downloads) mein file banani hai?",
            error_code="PATH_OUTSIDE_APPROVED_ROOT",
        )

    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.create_file",
        arguments=payload,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "files.create_file", req)
    from dataclasses import replace

    return replace(res, message=_format_mutation_message(res, "create_file"))


def _execute_rename_with_confirmation(
    context: CommandContext,
    parsed: ParsedCommand,
    tool_id: str,
    payload: dict[str, Any],
) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id=tool_id,
        arguments=payload,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, tool_id, req)
    if res.status == CommandResultStatus.REQUIRES_CONFIRMATION and res.data.get("confirmation_reference"):
        context.services[_PENDING_MUTATION_KEY] = {
            "session_id": context.session_manager.session_id,
            "tool_id": tool_id,
            "arguments": dict(payload),
            "confirmation_reference": str(res.data["confirmation_reference"]),
        }
    from dataclasses import replace

    return replace(res, message=_format_mutation_message(res, tool_id))


def handle_files_rename_file(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    return _execute_rename_with_confirmation(context, parsed, "files.rename_file", payload)


def handle_files_rename_folder(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    return _execute_rename_with_confirmation(context, parsed, "files.rename_folder", payload)


def handle_files_rename_confirm(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    pending = context.services.get(_PENDING_MUTATION_KEY)
    if not isinstance(pending, dict) or pending.get("session_id") != context.session_manager.session_id:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="files.rename_confirm",
            status=CommandResultStatus.INVALID_INPUT,
            message="Abhi koi pending file or folder rename confirmation request available nahi hai.",
            error_code="CONFIRMATION_INVALID",
        )
    context.services.pop(_PENDING_MUTATION_KEY, None)
    tool_id = str(pending["tool_id"])
    args = dict(pending["arguments"])
    conf_ref = str(pending["confirmation_reference"])
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id=tool_id,
        arguments=args,
        dry_run=_is_dry_run(parsed),
        confirmation_reference=conf_ref,
    )
    res = execute_tool_request_from_command(context, tool_id, req)
    from dataclasses import replace

    return replace(res, message=_format_mutation_message(res, tool_id))


def handle_files_last_mutation(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.last_mutation",
        arguments={},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "files.last_mutation", req)


def handle_files_mutation_capabilities(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="files.mutation_capabilities",
        arguments={},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "files.mutation_capabilities", req)
