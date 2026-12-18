"""Sequential WorkflowEngine with state machine, confirmation binding, deadlines, cancellation, and resume."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import WorkflowsConfig
from jarvis_lite.tools.context import ExecutionContext
from jarvis_lite.tools.contracts import (
    ActionResult,
    ActionResultStatus,
    ToolRequest,
    TrustedInputSource,
)
from jarvis_lite.tools.file_control.tool_handlers import _files_service
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflow_control.compiler import WorkflowCompiler
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import (
    CompiledWorkflowPlan,
    PreflightReport,
    RecoveryOption,
    StepExecutionReceipt,
    StepStatus,
    UndoExecutionResult,
    WorkflowConfirmationChallenge,
    WorkflowDefinition,
    WorkflowExecutionReceipt,
    WorkflowFailurePolicy,
    WorkflowStatus,
    utc_now_iso,
)
from jarvis_lite.tools.workflow_control.preflight import run_workflow_preflight
from jarvis_lite.tools.workflow_control.references import resolve_runtime_output_bindings
from jarvis_lite.tools.workflow_control.undo import UndoEligibilityService, assess_undo_and_recovery

_WF_LOGGER = logging.getLogger("jarvis_lite.workflows")


@dataclass
class _PendingExecutionState:
    run_id: str
    definition: WorkflowDefinition
    plan: CompiledWorkflowPlan
    preflight: PreflightReport
    next_step_index: int
    step_receipts: list[StepExecutionReceipt] = field(default_factory=list)
    verified_outputs: dict[str, tuple[str, dict[str, Any]]] = field(default_factory=dict)
    completed_effects: list[str] = field(default_factory=list)
    unresolved_effects: list[str] = field(default_factory=list)
    failed_steps_set: set[str] = field(default_factory=set)
    workflow_confirmation_id: str | None = None
    step_confirmation_id: str | None = None
    pending_step_id: str | None = None
    started_at_utc: str = field(default_factory=utc_now_iso)
    started_monotonic: float = field(default_factory=time.monotonic)
    expires_at_monotonic: float = 0.0


def _build_confirmation_summary(definition: WorkflowDefinition, plan: CompiledWorkflowPlan) -> tuple[str, ...]:
    lines = [f"Workflow: {definition.display_name} ({definition.workflow_id} v{definition.version})"]
    for idx, st in enumerate([s for s in plan.resolved_steps if s.active], start=1):
        lines.append(f"{idx}. {st.display_name} [{st.tool_id}]")
    lines.append("Existing files will not be overwritten; source code will not be executed.")
    return tuple(lines)


class WorkflowEngine:
    """Thread-safe sequential workflow orchestrator routing every action through ToolExecutor."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        workflows_config: WorkflowsConfig | None = None,
        project_root: Path | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
        undo_service: UndoEligibilityService | None = None,
    ) -> None:
        self._tools = tool_registry
        self._cfg = workflows_config or WorkflowsConfig()
        self._project_root = project_root
        self._clock = clock_fn
        self._compiler = WorkflowCompiler(
            tool_registry=tool_registry,
            workflows_config=self._cfg,
            project_root=project_root,
            clock_fn=clock_fn,
        )
        self._undo = undo_service or UndoEligibilityService()
        self._exec_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._active_cancel: threading.Event | None = None

        self._plans: dict[str, tuple[CompiledWorkflowPlan, WorkflowDefinition]] = {}
        self._confirmations: dict[str, WorkflowConfirmationChallenge] = {}
        self._pending_runs: dict[str, _PendingExecutionState] = {}
        self._receipts: deque[WorkflowExecutionReceipt] = deque(maxlen=max(1, int(self._cfg.max_recent_receipts)))
        self._undo_receipts: deque[UndoExecutionResult] = deque(maxlen=10)

    def update_config(self, cfg: WorkflowsConfig) -> None:
        self._cfg = cfg
        self._compiler = WorkflowCompiler(
            tool_registry=self._tools,
            workflows_config=cfg,
            project_root=self._project_root,
            clock_fn=self._clock,
        )

    def cancel_active(self) -> bool:
        tok = self._active_cancel
        if tok is not None:
            tok.set()
            return True
        return False

    def clear_session_state(self) -> None:
        self.cancel_active()
        with self._state_lock:
            self._plans.clear()
            self._confirmations.clear()
            self._pending_runs.clear()
            self._receipts.clear()
            self._undo_receipts.clear()

    def _store_receipt(self, receipt: WorkflowExecutionReceipt) -> None:
        with self._state_lock:
            self._receipts.appendleft(receipt)

    def get_receipt(self, run_ref: str = "last", *, session_id: str | None = None) -> WorkflowExecutionReceipt:
        with self._state_lock:
            items = list(self._receipts)
            if session_id:
                items = [r for r in items if r.session_id == session_id]
            if not items:
                raise WorkflowControlError("WORKFLOW_RECEIPT_NOT_FOUND", "No workflow execution receipts found in current session.")
            if not run_ref or run_ref.lower() == "last":
                return items[0]
            for r in items:
                if r.run_id == run_ref:
                    return r
        raise WorkflowControlError("WORKFLOW_RECEIPT_NOT_FOUND", f"Workflow receipt '{run_ref}' was not found.")

    def list_history(self, *, session_id: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        with self._state_lock:
            items = list(self._receipts)
        if session_id:
            items = [r for r in items if r.session_id == session_id]
        return [r.to_public_dict() for r in items[: max(1, min(limit, 50))]]

    def _issue_confirmation(
        self,
        *,
        session_id: str,
        definition: WorkflowDefinition,
        plan: CompiledWorkflowPlan,
        scope: str = "workflow_plan",
        target_step_id: str | None = None,
    ) -> WorkflowConfirmationChallenge:
        now = self._clock()
        ch = WorkflowConfirmationChallenge(
            confirmation_id=f"wfconf_{uuid.uuid4().hex[:12]}",
            session_id=session_id,
            workflow_id=plan.workflow_id,
            workflow_version=plan.workflow_version,
            plan_id=plan.plan_id,
            plan_hash=plan.plan_hash,
            parameter_hash=plan.parameter_hash,
            scope=scope,
            target_step_id=target_step_id,
            summary_lines=_build_confirmation_summary(definition, plan),
            created_monotonic=now,
            expires_monotonic=now + float(self._cfg.confirmation_timeout_seconds),
        )
        with self._state_lock:
            self._confirmations[ch.confirmation_id] = ch
        return ch

    def reject_confirmation(self, confirmation_id: str, *, session_id: str) -> bool:
        with self._state_lock:
            ch = self._confirmations.get(confirmation_id)
            if ch is None or ch.session_id != session_id:
                return False
            ch.rejected = True
            return True

    def _consume_confirmation(
        self,
        confirmation_id: str,
        *,
        session_id: str,
        definition: WorkflowDefinition,
        plan: CompiledWorkflowPlan,
    ) -> WorkflowConfirmationChallenge:
        now = self._clock()
        with self._state_lock:
            ch = self._confirmations.get(confirmation_id)
        if ch is None:
            raise WorkflowControlError("WORKFLOW_CONFIRMATION_REQUIRED", f"Unknown workflow confirmation reference '{confirmation_id}'.")
        if ch.rejected:
            raise WorkflowControlError("WORKFLOW_CONFIRMATION_REQUIRED", "Workflow confirmation was explicitly rejected.")
        if ch.consumed:
            raise WorkflowControlError("WORKFLOW_CONFIRMATION_REQUIRED", "Workflow confirmation reference was already used.")
        if now > ch.expires_monotonic:
            raise WorkflowControlError("WORKFLOW_RESUME_EXPIRED", "Workflow confirmation expired; please preview again.")
        if (
            ch.session_id != session_id
            or ch.workflow_id != plan.workflow_id
            or ch.workflow_version != definition.version
            or ch.plan_hash != plan.plan_hash
            or ch.parameter_hash != plan.parameter_hash
        ):
            raise WorkflowControlError(
                "WORKFLOW_PLAN_STALE",
                "Workflow definition, parameters, or session changed after confirmation preview; stale confirmation refused.",
            )
        ch.consumed = True
        return ch

    def preview(
        self,
        definition: WorkflowDefinition,
        raw_parameters: dict[str, Any] | None,
        *,
        context: ExecutionContext,
    ) -> dict[str, Any]:
        """Compile, run read-only preflight, and optionally issue confirmation challenge with zero mutations."""
        if context.cancellation_token.is_set():
            raise WorkflowControlError("CANCELLED", "Workflow preview cancelled before execution.")

        files_svc = _files_service(context) if context.services.get("files") is not None or context.config_snapshot is not None else None
        root_reg = files_svc.search_service.root_registry if files_svc is not None else None

        plan = self._compiler.compile(
            definition,
            raw_parameters,
            session_id=context.session_id,
            root_registry=root_reg,
        )
        preflight = run_workflow_preflight(
            plan,
            definition=definition,
            tool_registry=self._tools,
            context=context,
        )
        conf_id: str | None = None
        if preflight.passed and preflight.confirmation_required:
            ch = self._issue_confirmation(session_id=context.session_id, definition=definition, plan=plan)
            conf_id = ch.confirmation_id

        with self._state_lock:
            self._plans[plan.plan_id] = (plan, definition)

        _WF_LOGGER.info(
            "workflow_preview id=%s ver=%s plan_hash=%s preflight=%s",
            definition.workflow_id,
            definition.version,
            plan.plan_hash[:12],
            preflight.passed,
        )
        return {
            "dry_run": True,
            "workflow_id": definition.workflow_id,
            "workflow_version": definition.version,
            "display_name": definition.display_name,
            "plan": plan.to_public_dict(),
            "preflight": preflight.to_dict(),
            "confirmation_required": preflight.confirmation_required,
            "confirmation_reference": conf_id,
            "confirmation_summary": list(_build_confirmation_summary(definition, plan)) if conf_id else [],
            "message": (
                "Sir, workflow ki required applications aur permissions validate ho gayi hain."
                if preflight.passed
                else (preflight.issues[0].message if preflight.issues else "Workflow preflight checks failed.")
            ),
        }

    def run(
        self,
        definition: WorkflowDefinition,
        raw_parameters: dict[str, Any] | None,
        *,
        tool_executor: Any,
        context: ExecutionContext,
        confirmation_reference: str | None = None,
        plan_id: str | None = None,
        timeout_override_seconds: float | None = None,
    ) -> WorkflowExecutionReceipt:
        """Compile, preflight, confirm, and sequentially execute every step through ToolExecutor."""
        run_id = f"wfrun_{uuid.uuid4().hex[:12]}"
        started_utc = utc_now_iso()
        t0 = self._clock()

        if context.cancellation_token.is_set():
            rec = self._cancelled_before_start(run_id, definition, context.session_id, started_utc, t0)
            self._store_receipt(rec)
            return rec

        files_svc = _files_service(context) if context.services.get("files") is not None or context.config_snapshot is not None else None
        root_reg = files_svc.search_service.root_registry if files_svc is not None else None

        plan = self._compiler.compile(
            definition,
            raw_parameters,
            session_id=context.session_id,
            root_registry=root_reg,
            timeout_override_seconds=timeout_override_seconds,
        )

        # Verify plan consistency if caller explicitly referenced an earlier compiled plan_id
        if plan_id:
            with self._state_lock:
                stored = self._plans.get(plan_id)
            if stored is None:
                raise WorkflowControlError("WORKFLOW_PLAN_STALE", f"Previewed workflow plan '{plan_id}' was not found or expired.")
            prev_plan, prev_def = stored
            if self._clock() > prev_plan.expires_at_monotonic:
                raise WorkflowControlError("WORKFLOW_PLAN_STALE", "Previewed workflow plan expired; preview again.")
            if (
                prev_plan.definition_hash != definition.definition_hash
                or prev_plan.parameter_hash != plan.parameter_hash
                or prev_plan.workflow_version != definition.version
                or prev_plan.session_id != context.session_id
            ):
                raise WorkflowControlError(
                    "WORKFLOW_PLAN_STALE",
                    f"Workflow definition/parameters changed since preview plan '{plan_id}'; old plan rejected.",
                )
            _ = prev_def

        preflight = run_workflow_preflight(
            plan,
            definition=definition,
            tool_registry=self._tools,
            context=context,
        )
        if not preflight.passed:
            first = preflight.issues[0] if preflight.issues else None
            err_code = first.error_code if first else "WORKFLOW_PREFLIGHT_FAILED"
            msg = first.message if first else "Workflow preflight validation failed."
            receipt = WorkflowExecutionReceipt(
                run_id=run_id,
                workflow_id=definition.workflow_id,
                workflow_version=definition.version,
                plan_id=plan.plan_id,
                plan_hash=plan.plan_hash,
                definition_hash=definition.definition_hash,
                parameter_hash=plan.parameter_hash,
                session_id=context.session_id,
                status=WorkflowStatus.FAILED,
                started_at_utc=started_utc,
                completed_at_utc=utc_now_iso(),
                duration_ms=round((self._clock() - t0) * 1000.0, 2),
                total_steps=len([s for s in plan.resolved_steps if s.active]),
                verified_steps=0,
                failed_steps=0,
                skipped_steps=len([s for s in plan.resolved_steps if s.active]),
                cancelled_steps=0,
                step_receipts=(),
                completed_side_effects=(),
                unresolved_side_effects=(),
                failure_reason=msg,
                error_code=err_code,
                pending_step_id=first.step_id if first else None,
                confirmation_reference=None,
                recovery_options=(),
                undo_options=(),
                warnings=preflight.warnings,
            )
            self._store_receipt(receipt)
            return receipt

        if preflight.confirmation_required:
            if not confirmation_reference:
                ch = self._issue_confirmation(session_id=context.session_id, definition=definition, plan=plan)
                pending = _PendingExecutionState(
                    run_id=run_id,
                    definition=definition,
                    plan=plan,
                    preflight=preflight,
                    next_step_index=0,
                    workflow_confirmation_id=ch.confirmation_id,
                    pending_step_id=plan.resolved_steps[0].step_id if plan.resolved_steps else None,
                    started_at_utc=started_utc,
                    started_monotonic=t0,
                    expires_at_monotonic=self._clock() + float(self._cfg.pending_run_ttl_seconds),
                )
                with self._state_lock:
                    self._pending_runs[run_id] = pending
                receipt = WorkflowExecutionReceipt(
                    run_id=run_id,
                    workflow_id=definition.workflow_id,
                    workflow_version=definition.version,
                    plan_id=plan.plan_id,
                    plan_hash=plan.plan_hash,
                    definition_hash=definition.definition_hash,
                    parameter_hash=plan.parameter_hash,
                    session_id=context.session_id,
                    status=WorkflowStatus.AWAITING_CONFIRMATION,
                    started_at_utc=started_utc,
                    completed_at_utc=utc_now_iso(),
                    duration_ms=round((self._clock() - t0) * 1000.0, 2),
                    total_steps=len([s for s in plan.resolved_steps if s.active]),
                    verified_steps=0,
                    failed_steps=0,
                    skipped_steps=0,
                    cancelled_steps=0,
                    step_receipts=(),
                    completed_side_effects=(),
                    unresolved_side_effects=(),
                    failure_reason="Sir, main approved folder mein changes karunga. Existing files overwrite nahi hongi. Confirm karein?",
                    error_code="WORKFLOW_CONFIRMATION_REQUIRED",
                    pending_step_id=pending.pending_step_id,
                    confirmation_reference=ch.confirmation_id,
                    recovery_options=(
                        RecoveryOption(
                            option_id="confirm_resume",
                            kind="resume",
                            description=f"Resume pending run '{run_id}' with confirmation '{ch.confirmation_id}'.",
                            requires_confirmation=True,
                        ),
                    ),
                    undo_options=(),
                    warnings=preflight.warnings,
                )
                self._store_receipt(receipt)
                return receipt
            self._consume_confirmation(confirmation_reference, session_id=context.session_id, definition=definition, plan=plan)

        pending = _PendingExecutionState(
            run_id=run_id,
            definition=definition,
            plan=plan,
            preflight=preflight,
            next_step_index=0,
            started_at_utc=started_utc,
            started_monotonic=t0,
            expires_at_monotonic=self._clock() + float(self._cfg.pending_run_ttl_seconds),
        )
        return self._execute_from_state(pending, tool_executor=tool_executor, context=context)

    def resume(
        self,
        run_id: str,
        *,
        current_definition: WorkflowDefinition,
        tool_executor: Any,
        context: ExecutionContext,
        confirmation_reference: str | None = None,
        step_confirmation_reference: str | None = None,
    ) -> WorkflowExecutionReceipt:
        """Strictly resume an AWAITING_CONFIRMATION or PAUSED_FOR_USER workflow run from its pending step."""
        if context.cancellation_token.is_set():
            raise WorkflowControlError("CANCELLED", "Workflow resume cancelled before continuation.")

        with self._state_lock:
            pending = self._pending_runs.get(run_id)
        if pending is None:
            # Check if run finished or never existed to emit honest WORKFLOW_RESUME_UNSAFE vs NOT_FOUND
            existing = None
            try:
                existing = self.get_receipt(run_id, session_id=context.session_id)
            except WorkflowControlError:
                pass
            if existing is not None:
                raise WorkflowControlError(
                    "WORKFLOW_RESUME_UNSAFE",
                    f"Workflow run '{run_id}' is in terminal state '{existing.status.value}' and cannot be resumed.",
                )
            raise WorkflowControlError("WORKFLOW_RECEIPT_NOT_FOUND", f"No resumable workflow run '{run_id}' found.")

        now = self._clock()
        if now > pending.expires_at_monotonic:
            with self._state_lock:
                self._pending_runs.pop(run_id, None)
            raise WorkflowControlError("WORKFLOW_RESUME_EXPIRED", f"Pending workflow run '{run_id}' expired; start cleanly again.")

        if pending.plan.session_id != context.session_id:
            raise WorkflowControlError("WORKFLOW_RESUME_UNSAFE", "Pending workflow belongs to a different session.")

        if (
            current_definition.definition_hash != pending.plan.definition_hash
            or current_definition.version != pending.plan.workflow_version
        ):
            raise WorkflowControlError(
                "WORKFLOW_PLAN_STALE",
                "Workflow definition changed while paused; resumption aborted safely.",
            )

        if pending.workflow_confirmation_id and pending.next_step_index == 0:
            if not confirmation_reference:
                raise WorkflowControlError(
                    "WORKFLOW_CONFIRMATION_REQUIRED",
                    f"Provide workflow confirmation_reference '{pending.workflow_confirmation_id}' to continue.",
                )
            self._consume_confirmation(
                confirmation_reference,
                session_id=context.session_id,
                definition=current_definition,
                plan=pending.plan,
            )
            pending.workflow_confirmation_id = None

        # Re-run non-colliding permission/availability preflight before continuing
        if pending.next_step_index == 0:
            pf_now = run_workflow_preflight(
                pending.plan,
                definition=current_definition,
                tool_registry=self._tools,
                context=context,
            )
            if not pf_now.passed:
                first = pf_now.issues[0] if pf_now.issues else None
                raise WorkflowControlError(
                    first.error_code if first else "WORKFLOW_RESUME_UNSAFE",
                    first.message if first else "Resumption preflight failed.",
                )

        # Reset monotonic start clock cleanly ONLY for remaining active time if resumed after pause
        pending.started_monotonic = self._clock()
        return self._execute_from_state(
            pending,
            tool_executor=tool_executor,
            context=context,
            pending_step_confirmation_ref=step_confirmation_reference,
        )

    def _execute_from_state(
        self,
        state: _PendingExecutionState,
        *,
        tool_executor: Any,
        context: ExecutionContext,
        pending_step_confirmation_ref: str | None = None,
    ) -> WorkflowExecutionReceipt:
        if not self._exec_lock.acquire(timeout=0.05):
            raise WorkflowControlError("WORKFLOW_EXECUTION_BUSY", "Another workflow execution is currently active.")

        cancel_evt = threading.Event()
        self._active_cancel = cancel_evt
        plan = state.plan
        definition = state.definition
        deadline = state.started_monotonic + float(plan.timeout_seconds)

        failure_reason: str | None = None
        failure_code: str | None = None
        paused = False
        timed_out = False
        cancelled = False

        def _is_cancelled() -> bool:
            return cancel_evt.is_set() or context.cancellation_token.is_set()

        try:
            steps = plan.resolved_steps
            for idx in range(state.next_step_index, len(steps)):
                step = steps[idx]

                if _is_cancelled():
                    cancelled = True
                    failure_code = "CANCELLED"
                    failure_reason = "Sir, workflow rok diya hai. Jo steps complete ho chuke the, woh preserve kiye gaye hain."
                    self._mark_remaining_skipped(state, idx, reason="Cancelled by user.")
                    break

                if not step.active:
                    state.step_receipts.append(
                        StepExecutionReceipt(
                            step_id=step.step_id,
                            display_name=step.display_name,
                            tool_id=step.tool_id,
                            status=StepStatus.SKIPPED,
                            started_at_utc=utc_now_iso(),
                            completed_at_utc=utc_now_iso(),
                            duration_ms=0.0,
                            verified=False,
                            outcome="SKIPPED",
                            safe_message=step.skip_reason or "Optional step inactive.",
                        )
                    )
                    state.next_step_index = idx + 1
                    continue

                if any(d in state.failed_steps_set for d in step.depends_on):
                    state.step_receipts.append(
                        StepExecutionReceipt(
                            step_id=step.step_id,
                            display_name=step.display_name,
                            tool_id=step.tool_id,
                            status=StepStatus.SKIPPED,
                            started_at_utc=utc_now_iso(),
                            completed_at_utc=utc_now_iso(),
                            duration_ms=0.0,
                            verified=False,
                            outcome="SKIPPED",
                            safe_message="Skipped because prerequisite step did not complete cleanly.",
                        )
                    )
                    state.failed_steps_set.add(step.step_id)
                    state.next_step_index = idx + 1
                    continue

                rem_s = deadline - self._clock()
                if rem_s <= 0.05:
                    timed_out = True
                    failure_code = "WORKFLOW_TIMEOUT"
                    failure_reason = f"Workflow deadline ({plan.timeout_seconds:.0f}s) expired before step '{step.step_id}'."
                    self._mark_remaining_skipped(state, idx, reason="Workflow deadline exceeded.")
                    break

                st_start_utc = utc_now_iso()
                st_t0 = self._clock()

                try:
                    resolved_args = resolve_runtime_output_bindings(
                        step.resolved_static_arguments,
                        step.unresolved_output_refs,
                        verified_outputs_by_step=state.verified_outputs,
                    )
                except WorkflowControlError as exc:
                    state.step_receipts.append(
                        StepExecutionReceipt(
                            step_id=step.step_id,
                            display_name=step.display_name,
                            tool_id=step.tool_id,
                            status=StepStatus.FAILED,
                            started_at_utc=st_start_utc,
                            completed_at_utc=utc_now_iso(),
                            duration_ms=round((self._clock() - st_t0) * 1000.0, 2),
                            verified=False,
                            outcome="FAILED",
                            error_code=exc.error_code,
                            safe_message=exc.message,
                        )
                    )
                    state.failed_steps_set.add(step.step_id)
                    failure_code = exc.error_code
                    failure_reason = exc.message
                    self._mark_remaining_skipped(state, idx + 1, reason="Output binding failed.")
                    state.next_step_index = len(steps)
                    break

                step_timeout_ms = int(min(step.timeout_seconds, rem_s) * 1000.0)
                conf_to_pass = pending_step_confirmation_ref if idx == state.next_step_index else None
                pending_step_confirmation_ref = None

                # Build isolated per-step ExecutionContext honoring TrustedInputSource.WORKFLOW & shared services
                step_cancel = threading.Event()
                if _is_cancelled():
                    step_cancel.set()

                step_ctx = ExecutionContext(
                    session_id=context.session_id,
                    input_source=TrustedInputSource.WORKFLOW,
                    authenticated_local_session=context.authenticated_local_session,
                    user_authorization=context.user_authorization,
                    config_snapshot=context.config_snapshot,
                    permission_service=context.permission_service,
                    confirmation_service=context.confirmation_service,
                    cancellation_token=context.cancellation_token,
                    deadline_monotonic=self._clock() + (step_timeout_ms / 1000.0),
                    resource_manager=context.resource_manager,
                    logger=context.logger,
                    services=context.services,
                )

                req = ToolRequest(
                    request_id=f"{state.run_id}_{step.step_id}",
                    tool_id=step.tool_id,
                    arguments=resolved_args,
                    dry_run=False,
                    requested_timeout_ms=max(100, step_timeout_ms),
                    confirmation_reference=conf_to_pass,
                )

                res: ActionResult = tool_executor.execute(req, step_ctx)
                st_end_utc = utc_now_iso()
                st_dur = round((self._clock() - st_t0) * 1000.0, 2)
                verified_flag = bool(res.verification.get("verified"))
                outcome_str = res.outcome.value
                ev_list = [e.to_dict() for e in res.evidence]

                _WF_LOGGER.info(
                    "workflow_step run_id=%s wf=%s step=%s tool=%s status=%s outcome=%s dur_ms=%s err=%s",
                    state.run_id,
                    definition.workflow_id,
                    step.step_id,
                    step.tool_id,
                    res.status.value,
                    outcome_str,
                    st_dur,
                    res.error_code,
                )

                if res.status == ActionResultStatus.CANCELLED:
                    cancelled = True
                    state.step_receipts.append(
                        StepExecutionReceipt(
                            step_id=step.step_id,
                            display_name=step.display_name,
                            tool_id=step.tool_id,
                            status=StepStatus.CANCELLED,
                            started_at_utc=st_start_utc,
                            completed_at_utc=st_end_utc,
                            duration_ms=st_dur,
                            verified=False,
                            outcome=outcome_str,
                            error_code="CANCELLED",
                            side_effect_possible=res.side_effect_possible,
                            safe_message=res.safe_message,
                            observed_state=dict(res.observed_state),
                            verification_evidence=ev_list,
                        )
                    )
                    if res.side_effect_possible:
                        state.unresolved_effects.append(f"{step.step_id}:{step.tool_id} (uncertain during cancellation)")
                    failure_code = "CANCELLED"
                    failure_reason = "Sir, workflow rok diya hai. Jo steps complete ho chuke the, woh preserve kiye gaye hain."
                    self._mark_remaining_skipped(state, idx + 1, reason="Workflow cancelled.")
                    state.next_step_index = len(steps)
                    break

                if res.status == ActionResultStatus.NEEDS_CONFIRMATION:
                    paused = True
                    state.pending_step_id = step.step_id
                    state.step_confirmation_id = res.confirmation_reference
                    state.step_receipts.append(
                        StepExecutionReceipt(
                            step_id=step.step_id,
                            display_name=step.display_name,
                            tool_id=step.tool_id,
                            status=StepStatus.AWAITING_CONFIRMATION,
                            started_at_utc=st_start_utc,
                            completed_at_utc=st_end_utc,
                            duration_ms=st_dur,
                            verified=False,
                            outcome=outcome_str,
                            error_code=res.error_code or "CONFIRMATION_REQUIRED",
                            side_effect_possible=False,
                            safe_message=res.safe_message,
                            observed_state=dict(res.observed_state),
                            confirmation_reference=res.confirmation_reference,
                        )
                    )
                    state.next_step_index = idx
                    failure_code = "WORKFLOW_CONFIRMATION_REQUIRED"
                    failure_reason = res.safe_message
                    break

                outcome_accepted = outcome_str in step.accepted_outcomes
                if res.status == ActionResultStatus.OK and outcome_accepted and (not step.verification_required or verified_flag):
                    st_stat = StepStatus.VERIFIED if verified_flag else StepStatus.COMPLETED_UNVERIFIED
                    state.step_receipts.append(
                        StepExecutionReceipt(
                            step_id=step.step_id,
                            display_name=step.display_name,
                            tool_id=step.tool_id,
                            status=st_stat,
                            started_at_utc=st_start_utc,
                            completed_at_utc=st_end_utc,
                            duration_ms=st_dur,
                            verified=verified_flag,
                            outcome=outcome_str,
                            side_effect_possible=res.side_effect_possible,
                            safe_message=res.safe_message,
                            observed_state=dict(res.observed_state),
                            verification_evidence=ev_list,
                        )
                    )
                    if res.side_effect_possible:
                        state.completed_effects.append(f"{step.step_id}:{step.tool_id}")
                    state.verified_outputs[step.step_id] = (step.tool_id, dict(res.observed_state))
                    state.next_step_index = idx + 1
                    continue

                # Step failed or failed verification requirement (automatic_mutation_retries strictly 0)
                st_fail_stat = (
                    StepStatus.COMPLETED_UNVERIFIED
                    if (res.status == ActionResultStatus.OK and step.verification_required and not verified_flag)
                    else StepStatus.FAILED
                )
                eff_err = res.error_code or ("WORKFLOW_STEP_UNVERIFIED" if st_fail_stat == StepStatus.COMPLETED_UNVERIFIED else "WORKFLOW_STEP_FAILED")
                state.step_receipts.append(
                    StepExecutionReceipt(
                        step_id=step.step_id,
                        display_name=step.display_name,
                        tool_id=step.tool_id,
                        status=st_fail_stat,
                        started_at_utc=st_start_utc,
                        completed_at_utc=st_end_utc,
                        duration_ms=st_dur,
                        verified=verified_flag,
                        outcome=outcome_str,
                        error_code="WORKFLOW_STEP_UNVERIFIED" if st_fail_stat == StepStatus.COMPLETED_UNVERIFIED else "WORKFLOW_STEP_FAILED",
                        underlying_error_code=eff_err,
                        side_effect_possible=res.side_effect_possible,
                        safe_message=res.safe_message,
                        observed_state=dict(res.observed_state),
                        verification_evidence=ev_list,
                    )
                )
                state.failed_steps_set.add(step.step_id)
                if res.side_effect_possible:
                    state.unresolved_effects.append(f"{step.step_id}:{step.tool_id} (unverified/failed)")

                if not step.required and step.failure_policy == WorkflowFailurePolicy.CONTINUE_OPTIONAL_ONLY:
                    state.next_step_index = idx + 1
                    continue

                failure_code = eff_err
                failure_reason = res.safe_message
                self._mark_remaining_skipped(state, idx + 1, reason=f"Stopped due to failure at step '{step.step_id}'.")
                state.next_step_index = len(steps)
                break

            # Finalize workflow status accurately from observed steps
            verified_cnt = sum(1 for s in state.step_receipts if s.status in {StepStatus.VERIFIED, StepStatus.COMPLETED_UNVERIFIED})
            failed_cnt = sum(1 for s in state.step_receipts if s.status == StepStatus.FAILED or (s.status == StepStatus.COMPLETED_UNVERIFIED and s.error_code == "WORKFLOW_STEP_UNVERIFIED"))
            skipped_cnt = sum(1 for s in state.step_receipts if s.status == StepStatus.SKIPPED)
            cancelled_cnt = sum(1 for s in state.step_receipts if s.status == StepStatus.CANCELLED)

            if paused:
                wf_status = WorkflowStatus.PAUSED_FOR_USER
                with self._state_lock:
                    self._pending_runs[state.run_id] = state
            else:
                with self._state_lock:
                    self._pending_runs.pop(state.run_id, None)
                if cancelled:
                    wf_status = WorkflowStatus.CANCELLED
                elif timed_out:
                    wf_status = WorkflowStatus.TIMED_OUT
                elif failed_cnt > 0:
                    wf_status = (
                        WorkflowStatus.PARTIALLY_COMPLETED
                        if (state.completed_effects or verified_cnt > 0)
                        else WorkflowStatus.FAILED
                    )
                elif any(s.status == StepStatus.SKIPPED and s.step_id in state.failed_steps_set for s in state.step_receipts) or any(
                    s.status == StepStatus.COMPLETED_UNVERIFIED for s in state.step_receipts
                ):
                    wf_status = WorkflowStatus.COMPLETED_WITH_WARNINGS
                else:
                    wf_status = WorkflowStatus.COMPLETED

            draft_receipt = WorkflowExecutionReceipt(
                run_id=state.run_id,
                workflow_id=definition.workflow_id,
                workflow_version=definition.version,
                plan_id=plan.plan_id,
                plan_hash=plan.plan_hash,
                definition_hash=definition.definition_hash,
                parameter_hash=plan.parameter_hash,
                session_id=context.session_id,
                status=wf_status,
                started_at_utc=state.started_at_utc,
                completed_at_utc=utc_now_iso(),
                duration_ms=round((self._clock() - state.started_monotonic) * 1000.0, 2),
                total_steps=len([s for s in steps if s.active]),
                verified_steps=verified_cnt,
                failed_steps=failed_cnt,
                skipped_steps=skipped_cnt,
                cancelled_steps=cancelled_cnt,
                step_receipts=tuple(state.step_receipts),
                completed_side_effects=tuple(state.completed_effects),
                unresolved_side_effects=tuple(state.unresolved_effects),
                failure_reason=failure_reason,
                error_code=failure_code,
                pending_step_id=state.pending_step_id if paused else None,
                confirmation_reference=state.step_confirmation_id if paused else None,
                recovery_options=(),
                undo_options=(),
                warnings=state.preflight.warnings,
            )

            undo_opts, rec_opts = assess_undo_and_recovery(draft_receipt, context=context)
            if paused:
                rec_opts.insert(
                    0,
                    RecoveryOption(
                        option_id="resume_step",
                        kind="resume",
                        description=f"Resume paused workflow '{state.run_id}' at step '{state.pending_step_id}' with step confirmation.",
                        target_step_id=state.pending_step_id,
                        requires_confirmation=True,
                    ),
                )

            final_receipt = WorkflowExecutionReceipt(
                **{
                    **draft_receipt.__dict__,
                    "recovery_options": tuple(rec_opts),
                    "undo_options": tuple(undo_opts),
                }
            )
            self._store_receipt(final_receipt)
            return final_receipt
        finally:
            self._active_cancel = None
            self._exec_lock.release()

    def _mark_remaining_skipped(self, state: _PendingExecutionState, start_idx: int, *, reason: str) -> None:
        now_s = utc_now_iso()
        for rem in state.plan.resolved_steps[start_idx:]:
            if rem.active:
                state.step_receipts.append(
                    StepExecutionReceipt(
                        step_id=rem.step_id,
                        display_name=rem.display_name,
                        tool_id=rem.tool_id,
                        status=StepStatus.SKIPPED,
                        started_at_utc=now_s,
                        completed_at_utc=now_s,
                        duration_ms=0.0,
                        verified=False,
                        outcome="SKIPPED",
                        safe_message=reason,
                    )
                )

    def _cancelled_before_start(
        self,
        run_id: str,
        definition: WorkflowDefinition,
        session_id: str,
        started_utc: str,
        t0: float,
    ) -> WorkflowExecutionReceipt:
        return WorkflowExecutionReceipt(
            run_id=run_id,
            workflow_id=definition.workflow_id,
            workflow_version=definition.version,
            plan_id="",
            plan_hash="",
            definition_hash=definition.definition_hash,
            parameter_hash="",
            session_id=session_id,
            status=WorkflowStatus.CANCELLED,
            started_at_utc=started_utc,
            completed_at_utc=utc_now_iso(),
            duration_ms=round((self._clock() - t0) * 1000.0, 2),
            total_steps=len(definition.steps),
            verified_steps=0,
            failed_steps=0,
            skipped_steps=len(definition.steps),
            cancelled_steps=0,
            step_receipts=(),
            completed_side_effects=(),
            unresolved_side_effects=(),
            failure_reason="Workflow cancelled before compilation.",
            error_code="CANCELLED",
            pending_step_id=None,
            confirmation_reference=None,
            recovery_options=(),
            undo_options=(),
        )

    def preview_undo(self, *, run_ref: str = "last", context: ExecutionContext) -> dict[str, Any]:
        rec = self.get_receipt(run_ref, session_id=context.session_id)
        return self._undo.preview_undo(rec, context=context)

    def execute_undo(
        self,
        *,
        run_ref: str = "last",
        undo_id: str,
        tool_executor: Any,
        context: ExecutionContext,
        confirmation_reference: str | None = None,
    ) -> UndoExecutionResult:
        rec = self.get_receipt(run_ref, session_id=context.session_id)
        if rec.session_id != context.session_id:
            raise WorkflowControlError("WORKFLOW_PERMISSION_DENIED", "Cannot execute undo for another session's receipt.")
        res = self._undo.execute_undo(
            rec,
            undo_id=undo_id,
            tool_executor=tool_executor,
            context=context,
            confirmation_reference=confirmation_reference,
        )
        with self._state_lock:
            self._undo_receipts.appendleft(res)
        return res
