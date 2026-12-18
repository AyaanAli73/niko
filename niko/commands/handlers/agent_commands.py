"""Trusted in-session command handlers for Part 9.1 AgentController."""

from __future__ import annotations

from niko.agent.controller import AgentController
from niko.agent.errors import AgentError
from niko.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)


def _get_or_create_agent(context: CommandContext) -> AgentController:
    ctrl = context.services.get("agent_controller")
    if isinstance(ctrl, AgentController):
        return ctrl
    cfg = context.config_manager.get_config()
    ctrl = AgentController(
        config=cfg,
        tool_executor=context.services.get("tool_executor"),
    )
    context.services["agent_controller"] = ctrl
    return ctrl


def handle_agent_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    ctrl = _get_or_create_agent(context)
    st = ctrl.get_status()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="agent.status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Agent state={st['state']}, active_jobs={st['active_job_count']}, "
            f"ownership={st['subsystems']['desktop_input_ownership']}, "
            f"estop={st['subsystems']['emergency_stop_latch']}."
        ),
        data=st,
    )


def handle_agent_current_job(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    ctrl = _get_or_create_agent(context)
    job = ctrl.active_job
    if job is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="agent.current_job",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No active agent job is currently running.",
            error_code="NO_ACTIVE_JOB",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="agent.current_job",
        status=CommandResultStatus.SUCCESS,
        message=f"Active job {job.job_id}: state={job.active_state.value}, gen={job.generation}.",
        data={
            "job_id": job.job_id,
            "request_id": job.request_id,
            "state": job.active_state.value,
            "generation": job.generation,
        },
    )


def handle_agent_last_result(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    ctrl = _get_or_create_agent(context)
    hist = ctrl.get_recent_history()
    if not hist:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="agent.last_result",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No completed agent job in recent history.",
            error_code="NO_ACTIVE_JOB",
        )
    last = hist[-1]
    return CommandResult(
        request_id=context.request.request_id,
        command_id="agent.last_result",
        status=CommandResultStatus.SUCCESS,
        message=f"Last job {last['job_id']}: {last['terminal_state']} ({last['action_outcome']}).",
        data=last,
    )


def handle_agent_cancel_job(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    ctrl = _get_or_create_agent(context)
    res = ctrl.cancel_current_job(reason="User cancelled active job")
    if not res.get("cancelled"):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="agent.cancel",
            status=CommandResultStatus.NOT_AVAILABLE,
            message=str(res.get("message", "No active agent job.")),
            error_code=str(res.get("error_code", "NO_ACTIVE_JOB")),
            data=res,
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="agent.cancel",
        status=CommandResultStatus.SUCCESS,
        message=f"Cancelled job {res['job_id']}.",
        data=res,
    )


def handle_agent_emergency_stop(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    ctrl = _get_or_create_agent(context)
    res = ctrl.trigger_emergency_stop(reason="Trusted command emergency stop")
    return CommandResult(
        request_id=context.request.request_id,
        command_id="agent.emergency_stop",
        status=CommandResultStatus.SUCCESS,
        message=f"Emergency stop latched (cleanup_verified={res['cleanup_verified']}).",
        data=res,
    )


def handle_agent_reset_emergency_stop(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    ctrl = _get_or_create_agent(context)
    try:
        res = ctrl.reset_emergency_stop(explicit_approval=True)
        return CommandResult(
            request_id=context.request.request_id,
            command_id="agent.reset_emergency_stop",
            status=CommandResultStatus.SUCCESS,
            message="Emergency stop latch cleared.",
            data=res,
        )
    except AgentError as exc:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="agent.reset_emergency_stop",
            status=CommandResultStatus.FAILED,
            message=exc.message,
            error_code=exc.code,
        )


def handle_agent_plan_preview(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    from niko.agent.planner import MultiStepPlanner
    from niko.tools.catalog import register_builtin_tools
    from niko.tools.registry import ToolRegistry

    cfg = context.config_manager.get_config()
    reg = context.services.get("tool_registry") or register_builtin_tools(ToolRegistry())
    planner = MultiStepPlanner(config=cfg, tool_registry=reg)
    text = str(parsed.arguments.get("text") or context.request.raw_text or "").strip()
    res = planner.plan(text, job_id=f"preview_{context.request.request_id}")
    if res.status == "READY" and res.validated_plan is not None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="agent.plan_preview",
            status=CommandResultStatus.SUCCESS,
            message=f"Plan ready ({len(res.validated_plan.steps)} steps, source={res.planner_source}).",
            data=res.validated_plan.to_dict(),
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="agent.plan_preview",
        status=CommandResultStatus.FAILED,
        message=res.clarification_question or res.unsupported_reason or ("; ".join(res.errors) or res.status),
        error_code=res.error_code or res.status,
    )


def handle_agent_context_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    from niko.agent.context.manager import ContextManager

    mgr = context.services.get("context_manager")
    if not isinstance(mgr, ContextManager):
        mgr = ContextManager(config=context.config_manager.get_config())
        context.services["context_manager"] = mgr
    st = mgr.get_status()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="agent.context_status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Context enabled={st['enabled']}, active_records={st['active_records']}, "
            f"result_sets={st['active_result_sets']}, ttl={st['ttl_seconds']}s."
        ),
        data=st,
    )


def handle_agent_context_clear(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    from niko.agent.context.manager import ContextManager

    mgr = context.services.get("context_manager")
    if not isinstance(mgr, ContextManager):
        mgr = ContextManager(config=context.config_manager.get_config())
        context.services["context_manager"] = mgr
    cleared = mgr.clear_context()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="agent.context_clear",
        status=CommandResultStatus.SUCCESS,
        message="Theek hai, current task context clear kar diya.",
        data={"cleared": cleared},
    )
