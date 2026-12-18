"""Command handlers routing managed browser tab and history commands through ToolExecutor."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    ParsedCommand,
)
from jarvis_lite.commands.tool_adapter import execute_tool_request_from_command
from jarvis_lite.tools.contracts import ToolRequest

_PAGE_ID_RE = re.compile(r"^P\d+$", re.IGNORECASE)
_ORDINAL_MAP = {
    "first": 1,
    "1st": 1,
    "pehla": 1,
    "second": 2,
    "2nd": 2,
    "dusre": 2,
    "dusra": 2,
    "third": 3,
    "3rd": 3,
    "teesre": 3,
    "teesra": 3,
    "fourth": 4,
    "4th": 4,
    "chauthe": 4,
}


def _parse_tab_selector_args(raw: str | None) -> dict[str, Any]:
    if not raw or not raw.strip():
        return {}
    tok = raw.strip()
    low = tok.lower()
    if low in _ORDINAL_MAP:
        return {"index": _ORDINAL_MAP[low]}
    if tok.lstrip("-").isdigit():
        return {"index": int(tok)}
    if _PAGE_ID_RE.match(tok):
        return {"page_id": tok.upper()}
    if "." in tok and " " not in tok:
        return {"host": low}
    return {"title": tok}


def _run_tab(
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


def handle_browser_tabs_list(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_tab(context, parsed, "browser.tabs_list")


def handle_browser_tabs_new(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    args: dict[str, Any] = {}
    if parsed.positional_args:
        target = " ".join(parsed.positional_args).strip()
        if target:
            args["target"] = target
    return _run_tab(context, parsed, "browser.tabs_new", args)


def handle_browser_tabs_select(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    raw = " ".join(parsed.positional_args).strip() if parsed.positional_args else None
    args = _parse_tab_selector_args(raw)
    return _run_tab(context, parsed, "browser.tabs_select", args)


def handle_browser_tabs_next(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_tab(context, parsed, "browser.tabs_next")


def handle_browser_tabs_previous(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_tab(context, parsed, "browser.tabs_previous")


def handle_browser_tabs_close(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    raw = " ".join(parsed.positional_args).strip() if parsed.positional_args else None
    args = _parse_tab_selector_args(raw)
    args["confirmed"] = False
    return _run_tab(context, parsed, "browser.tabs_close", args)


def handle_browser_tabs_close_confirm(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    raw = " ".join(parsed.positional_args).strip() if parsed.positional_args else None
    args = _parse_tab_selector_args(raw)
    args["confirmed"] = True
    return _run_tab(
        context,
        parsed,
        "browser.tabs_close",
        args,
        confirmation_reference="user_cli_tab_close_confirmed",
    )


def handle_browser_back(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_tab(context, parsed, "browser.back")


def handle_browser_forward(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_tab(context, parsed, "browser.forward")


def handle_browser_reload(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return _run_tab(context, parsed, "browser.reload")
