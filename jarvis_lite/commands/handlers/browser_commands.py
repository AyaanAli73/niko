"""Command handlers integrating BrowserToolService with the canonical ToolExecutor (Phase 03, Part 3.1)."""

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


def _strip_mode_suffix(args: list[str]) -> tuple[list[str], str | None]:
    """Extract optional 'normally' / 'in default browser' / '--mode default' suffix cleanly."""
    if not args:
        return args, None
    mode: str | None = None
    lowered_tokens = [t.lower() for t in args]
    # Check trailing 'in default browser' or 'in normal browser' or 'normally'
    if len(lowered_tokens) >= 3 and lowered_tokens[-3:] in (
        ["in", "default", "browser"],
        ["in", "normal", "browser"],
    ):
        return args[:-3], "default"
    if len(lowered_tokens) >= 2 and lowered_tokens[-2:] in (
        ["default", "browser"],
        ["normal", "browser"],
    ):
        return args[:-2], "default"
    if lowered_tokens[-1] in {"normally", "default"}:
        return args[:-1], "default"
    if len(lowered_tokens) >= 3 and lowered_tokens[-3:] in (
        ["in", "automation", "mode"],
        ["in", "managed", "mode"],
    ):
        return args[:-3], "managed"
    return args, mode


def handle_browser_launch(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    flags = set(parsed.flags)
    dry_run = "--dry-run" in flags
    args = [a for a in parsed.positional_args if a.lower() not in {"browser", "in", "mode", "to"}]

    browser_arg: str | None = None
    for tok in args:
        low = tok.lower()
        if low in {"chrome", "google_chrome"}:
            browser_arg = "chrome"
        elif low in {"edge", "msedge", "microsoft_edge"}:
            browser_arg = "edge"
        elif low == "auto":
            browser_arg = "auto"

    arguments: dict[str, Any] = {}
    if browser_arg:
        arguments["browser"] = browser_arg
    if "--persistent" in flags:
        arguments["profile_mode"] = "persistent"
    elif "--ephemeral" in flags:
        arguments["profile_mode"] = "ephemeral"
    if "--headless" in flags:
        arguments["headless"] = True

    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.launch",
        arguments=arguments,
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, "browser.launch", req)


def handle_browser_open_url(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    flags = set(parsed.flags)
    dry_run = "--dry-run" in flags
    raw_args = list(parsed.positional_args)

    # Support optional "--mode default" or "--default" flag
    explicit_mode: str | None = "default" if "--default" in flags else None
    cleaned: list[str] = []
    idx = 0
    while idx < len(raw_args):
        tok = raw_args[idx]
        if tok.lower() == "--mode" and idx + 1 < len(raw_args):
            explicit_mode = raw_args[idx + 1].lower()
            idx += 2
            continue
        cleaned.append(tok)
        idx += 1

    if "--mode" in flags and explicit_mode is None and cleaned:
        # Parser split '--mode' into parsed.flags leaving value as positional arg
        candidate_modes = {"managed", "default"}
        for m in list(cleaned):
            if m.lower() in candidate_modes:
                explicit_mode = m.lower()
                cleaned.remove(m)
                break

    cleaned, suffix_mode = _strip_mode_suffix(cleaned)
    mode = explicit_mode or suffix_mode or "managed"

    # Strip leading connector preposition such as 'to' from 'navigate browser to ...'
    if cleaned and cleaned[0].lower() in {"to", "url", "website"}:
        cleaned = cleaned[1:]

    target = " ".join(cleaned).strip()
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="browser.open_url",
            status=CommandResultStatus.INVALID_INPUT,
            message="Please specify a valid URL, domain, or website alias (e.g., 'open youtube' or 'open https://example.com').",
            error_code="BROWSER_INVALID_URL",
        )

    arguments: dict[str, Any] = {"target": target, "mode": mode}
    if "--headless" in flags and mode == "managed":
        arguments["headless"] = True

    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.open_url",
        arguments=arguments,
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, "browser.open_url", req)


def handle_browser_navigate(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    flags = set(parsed.flags)
    dry_run = "--dry-run" in flags
    cleaned = list(parsed.positional_args)
    if cleaned and cleaned[0].lower() in {"to", "url"}:
        cleaned = cleaned[1:]
    target = " ".join(cleaned).strip()
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="browser.navigate",
            status=CommandResultStatus.INVALID_INPUT,
            message="Please specify a target URL or website alias to navigate to.",
            error_code="BROWSER_INVALID_URL",
        )
    arguments: dict[str, Any] = {"url": target, "auto_launch": True}
    if "--headless" in flags:
        arguments["headless"] = True
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.navigate",
        arguments=arguments,
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, "browser.navigate", req)


def handle_browser_open_external(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    flags = set(parsed.flags)
    dry_run = "--dry-run" in flags
    cleaned = list(parsed.positional_args)
    if cleaned and cleaned[0].lower() in {"to", "url"}:
        cleaned = cleaned[1:]
    target = " ".join(cleaned).strip()
    if not target:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="browser.open_external",
            status=CommandResultStatus.INVALID_INPUT,
            message="Please specify a URL or website alias to open in the default browser.",
            error_code="BROWSER_INVALID_URL",
        )
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.open_external_url",
        arguments={"url": target},
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, "browser.open_external", req)


def handle_browser_status(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req_backends = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.list_backends",
        arguments={},
    )
    if parsed.matched_phrase in {"browser backends", "supported browsers"}:
        return execute_tool_request_from_command(context, "browser.status", req_backends)

    st_res = execute_tool_request_from_command(
        context,
        "browser.status",
        ToolRequest(request_id=context.request.request_id, tool_id="browser.status", arguments={}),
    )
    bk_res = execute_tool_request_from_command(context, "browser.status", req_backends)
    if st_res.data is not None and bk_res.data is not None:
        st_res.data["backends"] = bk_res.data.get("backends", [])
        st_res.data["playwright_ready"] = bk_res.data.get("playwright_ready")
    return st_res


def handle_browser_current_url(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.current_url",
        arguments={},
    )
    return execute_tool_request_from_command(context, "browser.current_url", req)


def handle_browser_page_info(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.page_info",
        arguments={},
    )
    return execute_tool_request_from_command(context, "browser.page_info", req)


def handle_browser_close(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in set(parsed.flags)
    req = ToolRequest(
        request_id=context.request.request_id,
        tool_id="browser.close",
        arguments={},
        dry_run=dry_run,
    )
    return execute_tool_request_from_command(context, "browser.close", req)
