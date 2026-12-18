"""Trusted command handlers for inspecting, confirming, and cancelling AI proposals."""

from __future__ import annotations

from typing import Any

from jarvis_lite.brain.planning.diagnostics import inspect_planner_readiness
from jarvis_lite.brain.planning.execution_bridge import AIExecutionBridge
from jarvis_lite.brain.planning.response_formatter import format_proposal_outcome_message
from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.commands.tool_adapter import (
    action_result_to_command_result,
    get_or_create_tool_executor,
)
from jarvis_lite.tools.registry import ToolRegistry


def _get_router(context: CommandContext) -> Any:
    return context.services.get("brain_router")


def handle_planner_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """Inspect Part 5.3 planner readiness, effective execution policy, and eligible tool count without loading."""
    router = _get_router(context)
    cfg = context.config_manager.get_config()
    treg = context.services.get("tool_registry")
    if not isinstance(treg, ToolRegistry):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="planner.status",
            status=CommandResultStatus.WARNING,
            message="ToolRegistry unavailable for planner status inspection.",
            error_code="TOOL_REGISTRY_MISSING",
        )
    svc = getattr(getattr(router, "planner_provider", None), "service", None) if router else None
    data = inspect_planner_readiness(config=cfg, tool_registry=treg, model_service=svc)
    msg = (
        f"AI Planner: enabled={data['planner_enabled']}, "
        f"effective_mode={data['effective_execution_mode']}, "
        f"eligible_tools={data['eligible_operational_tools']}, "
        f"assets_available={data['assets_available']}, "
        f"model_state={data['model_state']}."
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="planner.status",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data=data,
    )


def handle_planner_pending(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    """List active session-bound PendingAIProposals awaiting confirmation."""
    router = _get_router(context)
    if router is None or not hasattr(router, "structured_planner"):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="planner.pending",
            status=CommandResultStatus.WARNING,
            message="Structured planner unavailable.",
        )
    auth = router.structured_planner.authorization_manager
    pending = auth.list_pending(session_id=context.session_manager.session_id)
    if not pending:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="planner.pending",
            status=CommandResultStatus.SUCCESS,
            message="No active pending AI proposals.",
            data={"pending": []},
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="planner.pending",
        status=CommandResultStatus.SUCCESS,
        message=f"{len(pending)} pending AI proposal(s) awaiting confirmation.",
        data={"pending": [p.to_dict() for p in pending]},
    )


def handle_planner_confirm(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Explicitly confirm and execute the latest or ID-specified PendingAIProposal via ToolExecutor."""
    router = _get_router(context)
    if router is None or not hasattr(router, "structured_planner"):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="planner.confirm",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="Structured planner unavailable.",
            error_code="AI_PLANNER_DISABLED",
        )
    auth = router.structured_planner.authorization_manager
    target_pid = parsed.positional_args[0].strip() if parsed.positional_args else None
    pending = auth.get_pending(target_pid, session_id=context.session_manager.session_id)
    if pending is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="planner.confirm",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No matching unconsumed pending AI proposal found.",
            error_code="AI_CONFIRMATION_REQUIRED",
        )

    exec_inst = get_or_create_tool_executor(context)
    bridge = AIExecutionBridge(tool_executor=exec_inst, authorization_manager=auth)
    snap = None
    try:
        snap = context.config_manager.get_snapshot()
    except Exception:  # noqa: BLE001
        snap = None

    consumed, action_res = bridge.execute_confirmed_proposal(
        proposal_id=pending.proposal_id,
        session_id=context.session_manager.session_id,
        config_snapshot=snap,
        cancellation_token=context.cancellation_token,
        logger=context.logger,
        services=context.services,
    )
    cmd_res = action_result_to_command_result(context, "planner.confirm", action_res)
    formatted_msg = format_proposal_outcome_message(
        proposal=consumed.canonical_proposal if consumed else pending.canonical_proposal,
        action_result=action_res,
    )
    return CommandResult(
        request_id=cmd_res.request_id,
        command_id="planner.confirm",
        status=cmd_res.status,
        message=formatted_msg,
        data=cmd_res.data,
        warnings=cmd_res.warnings,
        error_code=cmd_res.error_code,
        duration_ms=cmd_res.duration_ms,
    )


def handle_planner_cancel(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Reject and invalidate a pending AI proposal in the current session."""
    router = _get_router(context)
    if router is None or not hasattr(router, "structured_planner"):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="planner.cancel",
            status=CommandResultStatus.SUCCESS,
            message="No pending AI proposals to cancel.",
        )
    target_pid = parsed.positional_args[0].strip() if parsed.positional_args else None
    cancelled_cnt = router.structured_planner.authorization_manager.cancel_pending(
        target_pid,
        session_id=context.session_manager.session_id,
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="planner.cancel",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Cancelled {cancelled_cnt} pending AI proposal(s); no desktop action was executed."
            if cancelled_cnt
            else "No matching active pending AI proposals were found."
        ),
        data={"cancelled_count": cancelled_cnt},
    )
