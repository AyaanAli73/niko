"""Adapters bridging Phase 01 command requests/contexts with the unified ToolExecutor."""

from __future__ import annotations

from typing import Any

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    InputSource,
    ParsedCommand,
)
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import ExecutionContext, create_trusted_context
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    ToolRequest,
    TrustedInputSource,
)
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry

_INPUT_SOURCE_MAP = {
    InputSource.CLI_INTERACTIVE: TrustedInputSource.CLI_INTERACTIVE,
    InputSource.CLI_ONESHOT: TrustedInputSource.CLI_ONESHOT,
    InputSource.VOICE: TrustedInputSource.VOICE,
    InputSource.DESKTOP_GUI: TrustedInputSource.DESKTOP_GUI,
    InputSource.INTERNAL_WORKFLOW: TrustedInputSource.WORKFLOW,
}


def get_or_create_tool_executor(context: CommandContext) -> ToolExecutor:
    """Return the shared finalized ToolExecutor bound to the current application session."""
    existing = context.services.get("tool_executor")
    if isinstance(existing, ToolExecutor):
        return existing
    reg = context.services.get("tool_registry")
    if not isinstance(reg, ToolRegistry):
        reg = ToolRegistry()
        register_builtin_tools(reg, finalize=True)
        context.services["tool_registry"] = reg
    ex = ToolExecutor(reg)
    context.services["tool_executor"] = ex
    return ex


def build_execution_context_from_command(context: CommandContext) -> ExecutionContext:
    """Build a trusted ExecutionContext from an active CommandContext."""
    context.services.setdefault("config_manager", context.config_manager)
    snap = None
    try:
        snap = context.config_manager.get_snapshot()
    except Exception:  # noqa: BLE001
        snap = None
    src = _INPUT_SOURCE_MAP.get(context.request.input_source, TrustedInputSource.CLI_INTERACTIVE)
    return create_trusted_context(
        session_id=context.session_manager.session_id,
        input_source=src,
        config_snapshot=snap,
        cancellation_token=context.cancellation_token,
        logger=context.logger,
        services=context.services,
    )


def action_result_to_command_result(
    context: CommandContext,
    command_id: str,
    action: ActionResult,
) -> CommandResult:
    """Translate canonical ActionResult into backward-compatible CommandResult."""
    if (
        action.error_code == "INVALID_APPLICATION"
        or action.observed_state.get("application_status") == "INVALID_APPLICATION"
    ):
        cmd_status = CommandResultStatus.UNKNOWN_COMMAND
    elif action.status == ActionResultStatus.OK:
        cmd_status = (
            CommandResultStatus.WARNING
            if action.outcome == ActionOutcome.UNVERIFIED
            else CommandResultStatus.SUCCESS
        )
    elif action.status == ActionResultStatus.NEEDS_CONFIRMATION:
        cmd_status = CommandResultStatus.REQUIRES_CONFIRMATION
    elif action.status == ActionResultStatus.CANCELLED:
        cmd_status = CommandResultStatus.CANCELLED
    else:
        fail_map = {
            ActionOutcome.TARGET_NOT_FOUND: CommandResultStatus.NOT_AVAILABLE,
            ActionOutcome.FEATURE_DISABLED: CommandResultStatus.NOT_AVAILABLE,
            ActionOutcome.UNSUPPORTED: CommandResultStatus.NOT_AVAILABLE,
            ActionOutcome.INVALID_ARGUMENT: CommandResultStatus.INVALID_INPUT,
            ActionOutcome.TARGET_AMBIGUOUS: CommandResultStatus.INVALID_INPUT,
        }
        cmd_status = fail_map.get(action.outcome, CommandResultStatus.FAILED)

    data: dict[str, Any] = dict(action.observed_state)
    data.setdefault("tool_id", action.tool_id)
    data["action_status"] = action.status.value
    data["outcome"] = action.outcome.value
    data["verification"] = dict(action.verification)
    data["cleanup_status"] = action.cleanup_status.value
    data["side_effect_possible"] = action.side_effect_possible
    if action.confirmation_reference:
        data["confirmation_reference"] = action.confirmation_reference

    return CommandResult(
        request_id=context.request.request_id,
        command_id=command_id,
        status=cmd_status,
        message=action.safe_message,
        data=data,
        warnings=list(action.warnings),
        error_code=action.error_code,
    )


def parsed_command_to_tool_request(
    command_id: str,
    parsed: ParsedCommand,
    context: CommandContext,
) -> ToolRequest | None:
    """Convert supported parsed text commands directly into typed ToolRequests."""
    dry_run = "--dry-run" in parsed.flags
    args = list(parsed.positional_args)

    if command_id == "apps.open":
        alias = " ".join(args).strip()
        if not alias:
            return None
        return ToolRequest(
            request_id=context.request.request_id,
            tool_id="apps.open",
            arguments={"alias": alias},
            dry_run=dry_run,
        )

    if command_id == "audio.set_volume":
        cleaned = [a for a in args if a.lower() not in {"to", "percent", "karo", "kar", "do", "set"}]
        if not cleaned:
            return None
        raw_val = cleaned[0].rstrip("%").strip()
        try:
            pct: Any = int(raw_val) if "." not in raw_val else float(raw_val)
        except ValueError:
            pct = raw_val
        return ToolRequest(
            request_id=context.request.request_id,
            tool_id="audio.set_volume",
            arguments={"percent": pct},
            dry_run=dry_run,
        )

    if command_id == "windows.focus" and args:
        return ToolRequest(
            request_id=context.request.request_id,
            tool_id="windows.focus",
            arguments={"window_id": " ".join(args).strip()},
            dry_run=dry_run,
        )

    if command_id == "keyboard.type_text" and len(args) >= 2:
        return ToolRequest(
            request_id=context.request.request_id,
            tool_id="keyboard.type_text",
            arguments={"target": args[0], "text": args[1]},
            dry_run=dry_run,
        )

    if command_id == "browser.launch":
        return ToolRequest(
            request_id=context.request.request_id,
            tool_id="browser.launch",
            arguments={"browser": args[0]} if args else {},
            dry_run=dry_run,
        )

    if command_id == "browser.open_url" and args:
        return ToolRequest(
            request_id=context.request.request_id,
            tool_id="browser.open_url",
            arguments={"target": " ".join(args).strip(), "mode": "default" if "--default" in parsed.flags else "managed"},
            dry_run=dry_run,
        )

    if command_id == "browser.navigate" and args:
        return ToolRequest(
            request_id=context.request.request_id,
            tool_id="browser.navigate",
            arguments={"url": " ".join(args).strip(), "auto_launch": True},
            dry_run=dry_run,
        )

    if command_id in {"browser.close", "browser.status", "browser.current_url", "browser.page_info"}:
        return ToolRequest(
            request_id=context.request.request_id,
            tool_id=command_id,
            arguments={},
            dry_run=dry_run,
        )

    return None


def execute_tool_request_from_command(
    context: CommandContext,
    command_id: str,
    tool_request: ToolRequest,
) -> CommandResult:
    """Execute a typed ToolRequest via the unified ToolExecutor inside CommandService."""
    executor = get_or_create_tool_executor(context)
    exec_ctx = build_execution_context_from_command(context)
    action = executor.execute(tool_request, exec_ctx)
    return action_result_to_command_result(context, command_id, action)
