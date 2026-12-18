"""Command handlers routing Part 4.4 EN/HI/Hinglish document commands through ToolExecutor."""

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


def _format_pdf_error_message(res: CommandResult) -> str:
    code = res.error_code
    if code == "PDF_ENCRYPTED":
        return "Sir, PDF encrypted hai. Aap ise viewer mein manually open kar sakte hain."
    if code == "PDF_DEPENDENCY_UNAVAILABLE":
        return "Sir, local PDF extraction package available nahi hai. Document opening abhi bhi use kar sakte hain."
    if code == "PDF_PROCESSING_TIMEOUT":
        return "Sir, PDF processing allowed time mein complete nahi hui."
    if code in {"PDF_MEMORY_LIMIT_REACHED", "PDF_PAGE_LIMIT_REACHED", "PDF_TOO_LARGE"}:
        return "Sir, PDF processing configured resource limit ke andar complete nahi ho payi."
    return res.message


def handle_documents_open_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k in {"root", "relative_path", "index", "snapshot_id", "file_id", "document", "viewer"} and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="documents.open",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "documents.open", req)


def handle_documents_get_metadata_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k in {"root", "relative_path", "index", "snapshot_id", "file_id", "document"} and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="documents.get_metadata",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "documents.get_metadata", req)


def handle_documents_status_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="documents.status",
        arguments={},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "documents.status", req)


def handle_documents_inspect_viewers_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="documents.inspect_viewers",
        arguments={},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "documents.inspect_viewers", req)


def handle_documents_clear_context_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="documents.clear_context",
        arguments={},
        dry_run=_is_dry_run(parsed),
    )
    return execute_tool_request_from_command(context, "documents.clear_context", req)


def handle_documents_pdf_metadata_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k in {"root", "relative_path", "index", "snapshot_id", "file_id", "document"} and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="documents.pdf_metadata",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "documents.pdf_metadata", req)
    return replace(res, message=_format_pdf_error_message(res))


def handle_documents_pdf_page_count_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k in {"root", "relative_path", "index", "snapshot_id", "file_id", "document"} and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="documents.pdf_page_count",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "documents.pdf_page_count", req)
    return replace(res, message=_format_pdf_error_message(res))


def handle_documents_pdf_extract_text_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k in {"root", "relative_path", "index", "snapshot_id", "file_id", "document", "page", "start_page", "end_page", "max_characters"}
        and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="documents.pdf_extract_text",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "documents.pdf_extract_text", req)
    if res.status == CommandResultStatus.SUCCESS and isinstance(res.data, dict) and res.data.get("pages"):
        pages = res.data["pages"]
        snippets: list[str] = []
        for p in pages:
            pnum = p["page_number"]
            txt = p.get("text") or ""
            if not txt.strip():
                snippets.append(f"[Page {pnum}]: Sir, is page se readable text extract nahi hua. Ye scanned, blank, ya unsupported page ho sakta hai.")
            else:
                snippets.append(f"[Page {pnum}]: {txt[:400]}" + ("..." if len(txt) > 400 else ""))
        return replace(res, message=f"{res.message}\n" + "\n".join(snippets))
    return replace(res, message=_format_pdf_error_message(res))


def handle_documents_pdf_search_cmd(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    payload = _load_payload(parsed)
    tool_args = {
        k: v
        for k, v in payload.items()
        if k in {"query", "root", "relative_path", "index", "snapshot_id", "file_id", "document", "start_page", "end_page", "case_sensitive", "whole_word", "match_limit"}
        and v is not None
    }
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="documents.pdf_search",
        arguments=tool_args,
        dry_run=_is_dry_run(parsed),
    )
    res = execute_tool_request_from_command(context, "documents.pdf_search", req)
    return replace(res, message=_format_pdf_error_message(res))
