"""Canonical ToolRegistry handlers for Phase 04 Part 4.5 workflows.* tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    ToolRequest,
    VerificationEvidence,
)
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import (
    UndoExecutionResult,
    WorkflowExecutionReceipt,
    WorkflowStatus,
)
from jarvis_lite.tools.workflows import WorkflowToolService


def _workflow_service(ctx: Any, tool_executor: Any = None) -> WorkflowToolService:
    svc = ctx.services.get("workflows")
    if isinstance(svc, WorkflowToolService):
        return svc

    mgr = ctx.services.get("config_manager")
    wf_cfg = None
    proj_root: Path | None = getattr(mgr, "_project_root", None) if mgr is not None else None
    if mgr is not None and hasattr(mgr, "get_config"):
        wf_cfg = mgr.get_config().workflows
    elif getattr(ctx, "config_snapshot", None) is not None:
        wf_cfg = ctx.config_snapshot.config.workflows

    t_reg = ctx.services.get("tool_registry")
    if t_reg is None and tool_executor is not None:
        t_reg = tool_executor.registry
    if t_reg is None:
        from jarvis_lite.tools.catalog import register_builtin_tools
        from jarvis_lite.tools.registry import ToolRegistry

        t_reg = ToolRegistry()
        register_builtin_tools(t_reg, finalize=True)
        ctx.services["tool_registry"] = t_reg

    svc = WorkflowToolService(
        tool_registry=t_reg,
        config_manager=mgr if isinstance(mgr, ConfigurationManager) else None,
        workflows_config=wf_cfg,
        project_root=proj_root,
    )
    ctx.services["workflows"] = svc
    ex = ctx.services.get("tool_executor") or tool_executor
    if ex is not None and hasattr(ex, "register_cancel_hook"):
        ex.register_cancel_hook(svc.cancel_active_workflow)
    return svc


def _get_tool_executor(ctx: Any) -> Any:
    ex = ctx.services.get("tool_executor")
    if ex is not None:
        return ex
    from jarvis_lite.tools.catalog import register_builtin_tools
    from jarvis_lite.tools.executor import ToolExecutor
    from jarvis_lite.tools.registry import ToolRegistry

    reg = ctx.services.get("tool_registry")
    if not isinstance(reg, ToolRegistry):
        reg = ToolRegistry()
        register_builtin_tools(reg, finalize=True)
        ctx.services["tool_registry"] = reg
    ex = ToolExecutor(reg)
    ctx.services["tool_executor"] = ex
    return ex


def _map_wf_error(code: str) -> tuple[ActionResultStatus, ActionOutcome]:
    if code == "WORKFLOW_DISABLED":
        return ActionResultStatus.FAILED, ActionOutcome.FEATURE_DISABLED
    if code == "WORKFLOW_CONFIRMATION_REQUIRED":
        return ActionResultStatus.NEEDS_CONFIRMATION, ActionOutcome.PERMISSION_DENIED
    if code == "WORKFLOW_PERMISSION_DENIED":
        return ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED
    if code in {"WORKFLOW_NOT_FOUND", "WORKFLOW_RECEIPT_NOT_FOUND"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_NOT_FOUND
    if code in {"WORKFLOW_PARAMETER_MISSING", "WORKFLOW_PARAMETER_INVALID", "WORKFLOW_DEFINITION_INVALID", "WORKFLOW_SCHEMA_UNSUPPORTED"}:
        return ActionResultStatus.FAILED, ActionOutcome.INVALID_ARGUMENT
    if code in {"WORKFLOW_TOOL_UNAVAILABLE", "WORKFLOW_UNDO_UNSUPPORTED"}:
        return ActionResultStatus.FAILED, ActionOutcome.UNSUPPORTED
    if code in {"WORKFLOW_PLAN_STALE", "WORKFLOW_UNDO_CONFLICT"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_CHANGED
    if code in {"WORKFLOW_CANCELLED", "CANCELLED"}:
        return ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED
    if code == "WORKFLOW_TIMEOUT":
        return ActionResultStatus.FAILED, ActionOutcome.TIMEOUT
    return ActionResultStatus.FAILED, ActionOutcome.FAILED


def _wf_error_result(req: ToolRequest, exc: WorkflowControlError, method: str) -> ActionResult:
    st, out = _map_wf_error(exc.error_code)
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=st,
        outcome=out,
        safe_message=exc.message,
        observed_state={"error_details": exc.details, "remediation": exc.remediation},
        error_code=exc.error_code,
        side_effect_possible=exc.side_effect_possible,
        verification={"method": method, "verified": False},
    )


def _receipt_to_action_result(req: ToolRequest, rec: WorkflowExecutionReceipt, method: str) -> ActionResult:
    obs = rec.to_public_dict()
    obs["automatic_rollback_performed"] = rec.automatic_rollback_performed
    any_side_effect = bool(rec.completed_side_effects or rec.unresolved_side_effects)

    if rec.status == WorkflowStatus.AWAITING_CONFIRMATION or rec.status == WorkflowStatus.PAUSED_FOR_USER:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.NEEDS_CONFIRMATION,
            outcome=ActionOutcome.PERMISSION_DENIED,
            safe_message=rec.failure_reason or "Workflow confirmation required before continuing.",
            observed_state=obs,
            error_code=rec.error_code or "WORKFLOW_CONFIRMATION_REQUIRED",
            confirmation_reference=rec.confirmation_reference,
            side_effect_possible=any_side_effect,
            verification={"method": method, "verified": False},
            warnings=list(rec.warnings),
        )
    if rec.status == WorkflowStatus.CANCELLED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=rec.failure_reason or "Sir, workflow rok diya hai. Jo steps complete ho chuke the, woh preserve kiye gaye hain.",
            observed_state=obs,
            error_code="CANCELLED",
            side_effect_possible=any_side_effect,
            verification={"method": method, "verified": False},
            warnings=list(rec.warnings),
        )
    if rec.status == WorkflowStatus.TIMED_OUT:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TIMEOUT,
            safe_message=rec.failure_reason or "Workflow execution deadline expired.",
            observed_state=obs,
            error_code="WORKFLOW_TIMEOUT",
            side_effect_possible=any_side_effect,
            verification={"method": method, "verified": False},
            warnings=list(rec.warnings),
        )
    if rec.status == WorkflowStatus.PARTIALLY_COMPLETED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.PARTIALLY_EXECUTED,
            safe_message=rec.failure_reason or "Workflow completed partially; earlier verified steps remain intact.",
            observed_state=obs,
            error_code=rec.error_code or "WORKFLOW_PARTIALLY_COMPLETED",
            side_effect_possible=True,
            verification={"method": method, "verified": False},
            warnings=list(rec.warnings),
        )
    if rec.status == WorkflowStatus.FAILED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.FAILED,
            safe_message=rec.failure_reason or "Workflow execution failed.",
            observed_state=obs,
            error_code=rec.error_code or "WORKFLOW_STEP_FAILED",
            side_effect_possible=any_side_effect,
            verification={"method": method, "verified": False},
            warnings=list(rec.warnings),
        )

    all_ok = rec.status == WorkflowStatus.COMPLETED
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED if all_ok else ActionOutcome.UNVERIFIED,
        safe_message=f"Bilkul sir, '{rec.workflow_id}' workflow complete ho gaya ({rec.verified_steps}/{rec.total_steps} steps verified).",
        observed_state=obs,
        side_effect_possible=any_side_effect,
        verification={"method": method, "verified": all_ok},
        evidence=(
            VerificationEvidence(
                verification_method=method,
                required_postcondition=f"Execute verified workflow '{rec.workflow_id}'",
                observed_postcondition=f"status={rec.status.value}, verified={rec.verified_steps}/{rec.total_steps}",
                verified=all_ok,
            ),
        ),
        warnings=list(rec.warnings),
    )


def handle_workflows_list(req: ToolRequest, ctx: Any) -> ActionResult:
    try:
        svc = _workflow_service(ctx)
        items = svc.list_workflows(context=ctx)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Found {len(items)} registered workflows.",
            observed_state={"count": len(items), "workflows": items},
            verification={"method": "WORKFLOW_REGISTRY_READ", "verified": True},
        )
    except WorkflowControlError as exc:
        return _wf_error_result(req, exc, "WORKFLOW_REGISTRY_READ")


def handle_workflows_inspect(req: ToolRequest, ctx: Any) -> ActionResult:
    try:
        svc = _workflow_service(ctx)
        data = svc.inspect_workflow(str(req.arguments["workflow_id"]), context=ctx)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Workflow '{data['definition']['workflow_id']}' v{data['definition']['version']} inspected.",
            observed_state=data,
            verification={"method": "WORKFLOW_REGISTRY_READ", "verified": True},
        )
    except WorkflowControlError as exc:
        return _wf_error_result(req, exc, "WORKFLOW_REGISTRY_READ")


def handle_workflows_preview(req: ToolRequest, ctx: Any) -> ActionResult:
    try:
        svc = _workflow_service(ctx)
        data = svc.preview(
            workflow_id=str(req.arguments["workflow_id"]),
            parameters=req.arguments.get("parameters"),
            context=ctx,
        )
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=data["message"],
            observed_state=data,
            side_effect_possible=False,
            verification={"method": "WORKFLOW_PREFLIGHT", "verified": bool(data["preflight"]["passed"])},
        )
    except WorkflowControlError as exc:
        return _wf_error_result(req, exc, "WORKFLOW_PREFLIGHT")


def handle_workflows_run(req: ToolRequest, ctx: Any) -> ActionResult:
    try:
        ex = _get_tool_executor(ctx)
        svc = _workflow_service(ctx, tool_executor=ex)
        wf_id = str(req.arguments["workflow_id"])
        params = req.arguments.get("parameters")
        if req.dry_run:
            return handle_workflows_preview(
                ToolRequest(
                    schema_version=req.schema_version,
                    request_id=req.request_id,
                    tool_id="workflows.preview",
                    arguments={"workflow_id": wf_id, **({"parameters": params} if params is not None else {})},
                    dry_run=True,
                ),
                ctx,
            )
        rec = svc.run(
            workflow_id=wf_id,
            parameters=params,
            tool_executor=ex,
            context=ctx,
            confirmation_reference=req.confirmation_reference,
            plan_id=req.arguments.get("plan_id"),
        )
        return _receipt_to_action_result(req, rec, "SEQUENTIAL_WORKFLOW_ORCHESTRATION")
    except WorkflowControlError as exc:
        return _wf_error_result(req, exc, "SEQUENTIAL_WORKFLOW_ORCHESTRATION")


def handle_workflows_status(req: ToolRequest, ctx: Any) -> ActionResult:
    try:
        svc = _workflow_service(ctx)
        run_ref = str(req.arguments.get("run") or "last")
        data = svc.status(run_ref=run_ref, context=ctx)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Workflow '{data['workflow_id']}' status: {data['status']} ({data['verified_steps']}/{data['total_steps']} verified).",
            observed_state=data,
            verification={"method": "WORKFLOW_RECEIPT_OBSERVATION", "verified": True},
        )
    except WorkflowControlError as exc:
        return _wf_error_result(req, exc, "WORKFLOW_RECEIPT_OBSERVATION")


def handle_workflows_history(req: ToolRequest, ctx: Any) -> ActionResult:
    try:
        svc = _workflow_service(ctx)
        lim = int(req.arguments.get("limit") or 10)
        items = svc.history(context=ctx, limit=lim)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Found {len(items)} session workflow receipt(s).",
            observed_state={"count": len(items), "receipts": items},
            verification={"method": "WORKFLOW_RECEIPT_OBSERVATION", "verified": True},
        )
    except WorkflowControlError as exc:
        return _wf_error_result(req, exc, "WORKFLOW_RECEIPT_OBSERVATION")


def handle_workflows_resume(req: ToolRequest, ctx: Any) -> ActionResult:
    try:
        ex = _get_tool_executor(ctx)
        svc = _workflow_service(ctx, tool_executor=ex)
        run_id = str(req.arguments.get("run_id") or "")
        if not run_id:
            last = svc.status(run_ref="last", context=ctx)
            run_id = str(last["run_id"])
        rec = svc.resume(
            run_id=run_id,
            tool_executor=ex,
            context=ctx,
            confirmation_reference=req.confirmation_reference or req.arguments.get("confirmation_reference"),
            step_confirmation_reference=req.arguments.get("step_confirmation_reference"),
        )
        return _receipt_to_action_result(req, rec, "SEQUENTIAL_WORKFLOW_ORCHESTRATION")
    except WorkflowControlError as exc:
        return _wf_error_result(req, exc, "SEQUENTIAL_WORKFLOW_ORCHESTRATION")


def handle_workflows_preview_undo(req: ToolRequest, ctx: Any) -> ActionResult:
    try:
        svc = _workflow_service(ctx)
        run_ref = str(req.arguments.get("run") or "last")
        data = svc.preview_undo(run_ref=run_ref, context=ctx)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=data["message"],
            observed_state=data,
            verification={"method": "UNDO_ELIGIBILITY_PREFLIGHT", "verified": True},
        )
    except WorkflowControlError as exc:
        return _wf_error_result(req, exc, "UNDO_ELIGIBILITY_PREFLIGHT")


def handle_workflows_execute_undo(req: ToolRequest, ctx: Any) -> ActionResult:
    try:
        ex = _get_tool_executor(ctx)
        svc = _workflow_service(ctx, tool_executor=ex)
        run_ref = str(req.arguments.get("run") or "last")
        undo_id = str(req.arguments["undo_id"])
        res: UndoExecutionResult = svc.execute_undo(
            run_ref=run_ref,
            undo_id=undo_id,
            tool_executor=ex,
            context=ctx,
            confirmation_reference=req.confirmation_reference,
        )
        if res.status == "NEEDS_CONFIRMATION":
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.NEEDS_CONFIRMATION,
                outcome=ActionOutcome.PERMISSION_DENIED,
                safe_message=res.message,
                observed_state=res.to_dict(),
                error_code=res.error_code or "WORKFLOW_UNDO_CONFIRMATION_REQUIRED",
                confirmation_reference=res.observed_state.get("tool_confirmation_reference"),
                verification={"method": "UNDO_COMPENSATION_TOOL", "verified": False},
            )
        ok = res.verified
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK if ok else ActionResultStatus.FAILED,
            outcome=ActionOutcome.VERIFIED if ok else ActionOutcome.FAILED,
            safe_message=res.message,
            observed_state=res.to_dict(),
            error_code=res.error_code,
            side_effect_possible=True,
            verification={"method": "UNDO_COMPENSATION_TOOL", "verified": ok},
        )
    except WorkflowControlError as exc:
        return _wf_error_result(req, exc, "UNDO_COMPENSATION_TOOL")
