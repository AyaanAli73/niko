"""Sequential multi-step WorkflowExecutor integrated with AgentController (Phase 09 Part 9.2)."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from typing import Any

from niko.agent.budgets import WorkflowBudgetTracker
from niko.agent.context.manager import ContextManager
from niko.agent.context.models import ContextResolutionStatus
from niko.agent.controller import AgentController
from niko.agent.errors import AgentError
from niko.agent.models import AgentEventType, AgentJob
from niko.agent.plan_schema import (
    PlanStep,
    PlanStepStatus,
    StepExecutionResult,
    ValidatedPlan,
    WorkflowExecutionResult,
    WorkflowStatus,
)
from niko.agent.planner import MultiStepPlanner, PlanningResult
from niko.agent.references import (
    EphemeralWorkflowResultStore,
    extract_safe_output_fields,
)
from niko.agent.retry_policy import evaluate_retry_eligibility
from niko.agent.state import AgentState
from niko.config.schema import NikoConfig
from niko.tools.context import ExecutionContext
from niko.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    ToolRequest,
    TrustedInputSource,
)
from niko.tools.executor import ToolExecutor
from niko.tools.registry import ToolRegistry

_VERIFIED_OUTCOMES: frozenset[ActionOutcome] = frozenset(
    {
        ActionOutcome.VERIFIED,
        ActionOutcome.ALREADY_IN_REQUESTED_STATE,
        ActionOutcome.DRY_RUN_COMPLETED,
    }
)


class WorkflowExecutor:
    """Executes validated multi-step plans sequentially under a single AgentJob."""

    def __init__(
        self,
        *,
        config: NikoConfig,
        controller: AgentController,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor | None = None,
        planner: MultiStepPlanner | None = None,
        context_manager: ContextManager | None = None,
        model_service: Any = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._controller = controller
        self._registry = tool_registry
        self._tool_executor = tool_executor
        self._planner = planner or MultiStepPlanner(
            config=config,
            tool_registry=tool_registry,
            model_service=model_service,
        )
        self._context_manager = context_manager
        self._clock = clock

    def preview_plan(self, user_text: str, *, job_id: str | None = None) -> PlanningResult:
        """Produce and validate a multi-step plan without executing any step."""
        return self._planner.plan(user_text, job_id=job_id or f"preview_{uuid.uuid4().hex[:8]}")

    def execute_instruction(
        self,
        user_text: str,
        *,
        session_id: str = "cli",
        input_source: str = "TYPED",
        confirm_fn: Callable[[ValidatedPlan, AgentJob], bool] | None = None,
        clarify_fn: Callable[[str, AgentJob], str | None] | None = None,
        dispatch_step_fn: Callable[[PlanStep, dict[str, Any], AgentJob], ActionResult] | None = None,
        pre_step_hook: Callable[[PlanStep, AgentJob], None] | None = None,
        post_step_hook: Callable[[PlanStep, ActionResult, AgentJob], None] | None = None,
        observed_items_by_step: dict[str, list[dict[str, Any]]] | None = None,
    ) -> WorkflowExecutionResult:
        """Admit a job, plan, optionally clarify/confirm, and execute sequentially."""
        job = self._controller.admit_job(
            request_id=f"req_{uuid.uuid4().hex[:10]}",
            original_request=user_text,
            normalized_request=user_text.strip(),
            session_id=session_id,
            input_source=input_source,
        )
        budget = WorkflowBudgetTracker(
            execution_timeout_seconds=float(self._config.agent.workflow.execution_timeout_seconds),
            job_lifetime_seconds=float(self._config.agent.workflow.job_lifetime_seconds),
            planning_timeout_seconds=float(self._config.agent.planning.planning_timeout_seconds),
            step_timeout_seconds=float(self._config.agent.workflow.step_timeout_seconds),
            clock=self._clock,
            started_at_monotonic=job.admitted_at_monotonic,
        )

        try:
            budget.check_planning_budget()
            effective_text = user_text
            if self._context_manager is not None:
                ctx_res = self._context_manager.resolve_user_input(
                    user_text,
                    job_id=job.job_id,
                    cancel_requested=job.cancel_event.is_set(),
                )
                if ctx_res.grounded_instruction == "__CONTEXT_CLEARED__":
                    self._finalize(
                        job,
                        terminal_state=AgentState.COMPLETED,
                        outcome="VERIFIED",
                        message=ctx_res.diagnostic_message,
                    )
                    return WorkflowExecutionResult(
                        plan_id=f"ctx_clr_{job.job_id}",
                        job_id=job.job_id,
                        status=WorkflowStatus.SUCCESS,
                        completed_steps=0,
                        total_steps=0,
                        step_results=(),
                        elapsed_ms=budget.elapsed_total_ms(),
                        safe_message=ctx_res.diagnostic_message,
                    )
                if ctx_res.resolution_status != ContextResolutionStatus.RESOLVED:
                    term = (
                        AgentState.CANCELLED
                        if ctx_res.resolution_status == ContextResolutionStatus.CANCELLED
                        else AgentState.FAILED
                    )
                    wf_st = (
                        WorkflowStatus.CANCELLED
                        if term == AgentState.CANCELLED
                        else WorkflowStatus.CLARIFICATION_REQUIRED
                        if ctx_res.clarification_question
                        else WorkflowStatus.FAILED
                    )
                    msg = ctx_res.clarification_question or ctx_res.diagnostic_message
                    self._finalize(job, terminal_state=term, outcome=ctx_res.resolution_status.value, message=msg)
                    return WorkflowExecutionResult(
                        plan_id=f"ctx_{job.job_id}",
                        job_id=job.job_id,
                        status=wf_st,
                        completed_steps=0,
                        total_steps=0,
                        step_results=(),
                        elapsed_ms=budget.elapsed_total_ms(),
                        cancelled=(term == AgentState.CANCELLED),
                        error_code=ctx_res.resolution_status.value,
                        safe_message=msg,
                    )
                if ctx_res.grounded_instruction:
                    effective_text = ctx_res.grounded_instruction

            plan_res = self._planner.plan(effective_text, job_id=job.job_id)

            if plan_res.status == "CLARIFICATION_REQUIRED":
                self._emit(job, AgentEventType.CLARIFICATION_REQUIRED, AgentState.CLARIFYING, "Clarification required.")
                if clarify_fn is not None:
                    answer = clarify_fn(plan_res.clarification_question, job)
                    if answer and not job.cancel_event.is_set():
                        self._emit(job, AgentEventType.CLARIFICATION_RECEIVED, AgentState.PLANNING, "Clarification received.")
                        plan_res = self._planner.plan(answer, job_id=job.job_id)
                if plan_res.status != "READY":
                    self._finalize(job, terminal_state=AgentState.FAILED, outcome="FAILED", message="Clarification unresolved.")
                    return WorkflowExecutionResult(
                        plan_id=f"none_{job.job_id}",
                        job_id=job.job_id,
                        status=WorkflowStatus.CLARIFICATION_REQUIRED,
                        completed_steps=0,
                        total_steps=0,
                        step_results=(),
                        elapsed_ms=budget.elapsed_total_ms(),
                        error_code=plan_res.error_code or "CLARIFICATION_REQUIRED",
                        safe_message=plan_res.clarification_question or "Clarification required before execution.",
                    )

            if plan_res.status in {"UNSUPPORTED", "FALLBACK_REQUIRED", "FAILED"} or plan_res.validated_plan is None:
                status = WorkflowStatus.UNSUPPORTED if plan_res.status == "UNSUPPORTED" else WorkflowStatus.FAILED
                self._finalize(
                    job,
                    terminal_state=AgentState.FAILED,
                    outcome=plan_res.error_code or plan_res.status,
                )
                return WorkflowExecutionResult(
                    plan_id=f"none_{job.job_id}",
                    job_id=job.job_id,
                    status=status,
                    completed_steps=0,
                    total_steps=0,
                    step_results=(),
                    elapsed_ms=budget.elapsed_total_ms(),
                    error_code=plan_res.error_code or plan_res.status,
                    safe_message=plan_res.unsupported_reason
                    or ("; ".join(plan_res.errors) if plan_res.errors else "Planning failed."),
                )

            plan = plan_res.validated_plan
            if plan.requires_confirmation:
                self._emit(job, AgentEventType.CONFIRMATION_REQUIRED, AgentState.CONFIRMING, "Plan confirmation required.")
                approved = bool(confirm_fn(plan, job)) if confirm_fn is not None else False
                if job.cancel_event.is_set():
                    self._finalize(job, terminal_state=AgentState.CANCELLED, outcome="CANCELLED", message="Cancelled during confirmation.")
                    return WorkflowExecutionResult(
                        plan_id=plan.plan_id,
                        job_id=job.job_id,
                        status=WorkflowStatus.CANCELLED,
                        completed_steps=0,
                        total_steps=len(plan.steps),
                        step_results=(),
                        elapsed_ms=budget.elapsed_total_ms(),
                        cancelled=True,
                        error_code="CANCELLED",
                        safe_message="Workflow cancelled before execution.",
                    )
                if not approved:
                    self._finalize(job, terminal_state=AgentState.CANCELLED, outcome="CONFIRMATION_REQUIRED", message="Confirmation declined.")
                    return WorkflowExecutionResult(
                        plan_id=plan.plan_id,
                        job_id=job.job_id,
                        status=WorkflowStatus.CONFIRMATION_REQUIRED,
                        completed_steps=0,
                        total_steps=len(plan.steps),
                        step_results=(),
                        elapsed_ms=budget.elapsed_total_ms(),
                        error_code="CONFIRMATION_REQUIRED",
                        safe_message=f"Confirmation required: {plan.confirmation_summary}",
                    )
                self._emit(job, AgentEventType.CONFIRMATION_RECEIVED, AgentState.EXECUTING, "Confirmation granted.")
            else:
                self._emit(job, AgentEventType.EXECUTION_STARTED, AgentState.EXECUTING, "Starting sequential workflow.")

            wf_result = self._execute_validated_plan(
                plan=plan,
                job=job,
                budget=budget,
                dispatch_step_fn=dispatch_step_fn,
                pre_step_hook=pre_step_hook,
                post_step_hook=post_step_hook,
            )
            if self._context_manager is not None and not wf_result.cancelled:
                self._context_manager.publisher.publish_from_workflow(
                    plan=plan,
                    result=wf_result,
                    job_generation=job.generation,
                    observed_items_by_step=observed_items_by_step,
                )
            return wf_result
        except AgentError as exc:
            if job.active_state not in {AgentState.COMPLETED, AgentState.CANCELLED, AgentState.FAILED}:
                self._finalize(job, terminal_state=AgentState.FAILED, outcome=exc.code, message=exc.message)
            return WorkflowExecutionResult(
                plan_id=f"err_{job.job_id}",
                job_id=job.job_id,
                status=WorkflowStatus.TIMED_OUT if "TIMEOUT" in exc.code else WorkflowStatus.FAILED,
                completed_steps=0,
                total_steps=0,
                step_results=(),
                elapsed_ms=budget.elapsed_total_ms(),
                timed_out="TIMEOUT" in exc.code,
                error_code=exc.code,
                safe_message=exc.message,
            )

    def _execute_validated_plan(
        self,
        *,
        plan: ValidatedPlan,
        job: AgentJob,
        budget: WorkflowBudgetTracker,
        dispatch_step_fn: Callable[[PlanStep, dict[str, Any], AgentJob], ActionResult] | None,
        pre_step_hook: Callable[[PlanStep, AgentJob], None] | None,
        post_step_hook: Callable[[PlanStep, ActionResult, AgentJob], None] | None,
    ) -> WorkflowExecutionResult:
        store = EphemeralWorkflowResultStore(job_id=job.job_id, plan_id=plan.plan_id)
        results: list[StepExecutionResult] = []
        verified_steps: set[str] = set()
        total_retries_used = 0
        cancelled = False
        timed_out = False
        failure_code: str | None = None
        failure_msg = ""

        budget.start_execution()
        try:
            for idx, step in enumerate(plan.steps):
                if job.cancel_event.is_set() or self._controller.emergency_stop.is_latched:
                    cancelled = True
                    failure_code = "CANCELLED"
                    failure_msg = "Workflow cancelled by user or emergency stop."
                    results.append(
                        StepExecutionResult(
                            step_id=step.step_id,
                            tool_id=step.tool_id,
                            status=PlanStepStatus.CANCELLED,
                            outcome="CANCELLED",
                            attempts=0,
                            elapsed_ms=0.0,
                            verified=False,
                            side_effect_possible=False,
                            error_code="CANCELLED",
                            safe_message=failure_msg,
                        )
                    )
                    break

                # Check dependencies
                unmet = [d for d in step.depends_on if d not in verified_steps]
                if unmet:
                    failure_code = failure_code or "DEPENDENCY_FAILED"
                    failure_msg = f"Skipped step '{step.step_id}' because dependency {unmet} did not succeed."
                    results.append(
                        StepExecutionResult(
                            step_id=step.step_id,
                            tool_id=step.tool_id,
                            status=PlanStepStatus.SKIPPED,
                            outcome="SKIPPED",
                            attempts=0,
                            elapsed_ms=0.0,
                            verified=False,
                            side_effect_possible=False,
                            error_code="DEPENDENCY_FAILED",
                            safe_message=failure_msg,
                        )
                    )
                    if self._config.agent.workflow.fail_fast_on_dependency_error:
                        continue
                    break

                # Check monotonic execution budget
                try:
                    step_timeout = budget.next_step_timeout_seconds(step.timeout_seconds)
                except AgentError as exc:
                    timed_out = True
                    failure_code = exc.code
                    failure_msg = exc.message
                    results.append(
                        StepExecutionResult(
                            step_id=step.step_id,
                            tool_id=step.tool_id,
                            status=PlanStepStatus.TIMED_OUT,
                            outcome="TIMEOUT",
                            attempts=0,
                            elapsed_ms=0.0,
                            verified=False,
                            side_effect_possible=False,
                            error_code=exc.code,
                            safe_message=exc.message,
                        )
                    )
                    break

                # Ensure state is EXECUTING for step 2..N
                if idx > 0 and job.active_state == AgentState.VERIFYING:
                    self._emit(job, AgentEventType.EXECUTION_STARTED, AgentState.EXECUTING, f"Starting step {step.step_id}.")

                # Resolve $ref arguments strictly from verified earlier step outputs
                try:
                    resolved_args = store.resolve_arguments(
                        step,
                        require_verified=self._config.agent.references.require_verified_source_step,
                        require_dep_edge=self._config.agent.references.require_dependency_edge,
                    )
                except AgentError as exc:
                    failure_code = exc.code
                    failure_msg = exc.message
                    results.append(
                        StepExecutionResult(
                            step_id=step.step_id,
                            tool_id=step.tool_id,
                            status=PlanStepStatus.FAILED,
                            outcome="FAILED",
                            attempts=0,
                            elapsed_ms=0.0,
                            verified=False,
                            side_effect_possible=False,
                            error_code=exc.code,
                            safe_message=exc.message,
                        )
                    )
                    break

                step_res, retries_added = self._run_single_step_with_retry(
                    step=step,
                    resolved_args=resolved_args,
                    job=job,
                    budget=budget,
                    step_timeout=step_timeout,
                    total_retries_used=total_retries_used,
                    dispatch_step_fn=dispatch_step_fn,
                    pre_step_hook=pre_step_hook,
                    post_step_hook=post_step_hook,
                )
                total_retries_used += retries_added
                results.append(step_res)

                if job.active_state == AgentState.EXECUTING:
                    self._emit(job, AgentEventType.EXECUTION_FINISHED, AgentState.VERIFYING, f"Verifying step {step.step_id}.")

                if step_res.verified:
                    verified_steps.add(step.step_id)
                    store.record_step_output(step.step_id, verified=True, fields=step_res.output_fields)
                else:
                    if step_res.status == PlanStepStatus.CANCELLED:
                        cancelled = True
                    if step_res.status == PlanStepStatus.TIMED_OUT:
                        timed_out = True
                    failure_code = step_res.error_code or "STEP_FAILED"
                    failure_msg = step_res.safe_message or f"Step '{step.step_id}' failed."
                    if self._config.agent.workflow.fail_fast_on_dependency_error:
                        continue
                    break

            completed_count = sum(1 for r in results if r.verified)
            total_steps = len(plan.steps)
            if cancelled:
                wf_status = WorkflowStatus.CANCELLED
                term_state = AgentState.CANCELLED
            elif timed_out:
                wf_status = WorkflowStatus.TIMED_OUT
                term_state = AgentState.FAILED
            elif completed_count == total_steps:
                wf_status = WorkflowStatus.SUCCESS
                term_state = AgentState.COMPLETED
            elif completed_count > 0:
                wf_status = WorkflowStatus.PARTIAL_SUCCESS
                term_state = AgentState.FAILED
            else:
                wf_status = WorkflowStatus.FAILED
                term_state = AgentState.FAILED

            if wf_status == WorkflowStatus.SUCCESS:
                msg = f"Completed all {total_steps} steps for '{plan.goal}'."
            elif wf_status == WorkflowStatus.PARTIAL_SUCCESS:
                msg = f"Completed {completed_count} of {total_steps} steps; stopped cleanly: {failure_msg}"
            else:
                msg = failure_msg or f"Workflow {wf_status.value.lower()} ({completed_count}/{total_steps} steps)."

            self._finalize(job, terminal_state=term_state, outcome=wf_status.value, message=msg)
            return WorkflowExecutionResult(
                plan_id=plan.plan_id,
                job_id=job.job_id,
                status=wf_status,
                completed_steps=completed_count,
                total_steps=total_steps,
                step_results=tuple(results),
                elapsed_ms=budget.elapsed_total_ms(),
                retries_used=total_retries_used,
                cancelled=cancelled,
                timed_out=timed_out,
                error_code=failure_code,
                safe_message=msg,
            )
        finally:
            store.clear()

    def _run_single_step_with_retry(
        self,
        *,
        step: PlanStep,
        resolved_args: dict[str, Any],
        job: AgentJob,
        budget: WorkflowBudgetTracker,
        step_timeout: float,
        total_retries_used: int,
        dispatch_step_fn: Callable[[PlanStep, dict[str, Any], AgentJob], ActionResult] | None,
        pre_step_hook: Callable[[PlanStep, AgentJob], None] | None,
        post_step_hook: Callable[[PlanStep, ActionResult, AgentJob], None] | None,
    ) -> tuple[StepExecutionResult, int]:
        tool_def = self._registry.get(step.tool_id)
        step_retries = 0
        attempts = 0
        step_start = self._clock()
        last_action_res: ActionResult | None = None

        while True:
            attempts += 1
            if job.cancel_event.is_set() or self._controller.emergency_stop.is_latched:
                return (
                    StepExecutionResult(
                        step_id=step.step_id,
                        tool_id=step.tool_id,
                        status=PlanStepStatus.CANCELLED,
                        outcome="CANCELLED",
                        attempts=attempts - 1,
                        elapsed_ms=round((self._clock() - step_start) * 1000.0, 2),
                        verified=False,
                        side_effect_possible=False,
                        error_code="CANCELLED",
                        safe_message="Cancelled before step execution.",
                    ),
                    step_retries,
                )

            if pre_step_hook is not None:
                pre_step_hook(step, job)

            def _do_dispatch(attempt: int = attempts) -> ActionResult:
                if dispatch_step_fn is not None:
                    return dispatch_step_fn(step, resolved_args, job)
                if self._tool_executor is None:
                    raise AgentError("TOOL_EXECUTOR_MISSING", "No ToolExecutor configured for workflow step.")
                req = ToolRequest(
                    tool_id=step.tool_id,
                    arguments=resolved_args,
                    request_id=f"{job.request_id}_{step.step_id}_{attempt}",
                    requested_timeout_ms=int(step_timeout * 1000),
                )
                ctx = ExecutionContext(
                    session_id=job.session_id,
                    input_source=TrustedInputSource.WORKFLOW,
                    user_authorization=step.confirmation_required,
                    cancellation_token=job.cancel_event,
                    deadline_monotonic=self._clock() + step_timeout,
                )
                return self._tool_executor.execute(req, ctx)

            last_action_res = self._controller.execution_facade.execute_action(
                job=job,
                dispatch_fn=_do_dispatch,
                requires_desktop_input=step.requires_desktop_input,
            )

            if post_step_hook is not None:
                post_step_hook(step, last_action_res, job)

            verified = (
                last_action_res.status == ActionResultStatus.OK
                and last_action_res.outcome in _VERIFIED_OUTCOMES
            )
            if verified:
                return (
                    StepExecutionResult(
                        step_id=step.step_id,
                        tool_id=step.tool_id,
                        status=PlanStepStatus.VERIFIED,
                        outcome=last_action_res.outcome.value,
                        attempts=attempts,
                        elapsed_ms=round((self._clock() - step_start) * 1000.0, 2),
                        verified=True,
                        side_effect_possible=False,
                        safe_message=last_action_res.safe_message,
                        output_fields=extract_safe_output_fields(last_action_res),
                    ),
                    step_retries,
                )

            decision = evaluate_retry_eligibility(
                tool_def=tool_def,
                step=step,
                result=last_action_res,
                step_retries_used=step_retries,
                total_retries_used=total_retries_used + step_retries,
                max_retries_per_step=self._config.agent.retry.max_retries_per_step,
                max_total_retries=self._config.agent.retry.max_total_retries,
                cancel_requested=job.cancel_event.is_set(),
                remaining_budget_seconds=budget.remaining_execution_seconds(),
            )
            if decision.should_retry:
                step_retries += 1
                continue

            step_status = PlanStepStatus.FAILED
            if last_action_res.outcome == ActionOutcome.CANCELLED:
                step_status = PlanStepStatus.CANCELLED
            elif last_action_res.outcome == ActionOutcome.TIMEOUT:
                step_status = PlanStepStatus.TIMED_OUT

            return (
                StepExecutionResult(
                    step_id=step.step_id,
                    tool_id=step.tool_id,
                    status=step_status,
                    outcome=last_action_res.outcome.value,
                    attempts=attempts,
                    elapsed_ms=round((self._clock() - step_start) * 1000.0, 2),
                    verified=False,
                    side_effect_possible=last_action_res.outcome == ActionOutcome.PARTIALLY_EXECUTED,
                    error_code=last_action_res.error_code or last_action_res.outcome.value,
                    safe_message=last_action_res.safe_message,
                ),
                step_retries,
            )

    def _emit(self, job: AgentJob, event_type: AgentEventType, target_state: AgentState, reason: str) -> None:
        self._controller.apply_event(
            job_id=job.job_id,
            job_generation=job.generation,
            event_type=event_type,
            target_state=target_state,
            reason=reason,
        )

    def _finalize(
        self,
        job: AgentJob,
        *,
        terminal_state: AgentState,
        outcome: str,
        message: str = "",
    ) -> None:
        self._controller.finalize_job(
            job_id=job.job_id,
            job_generation=job.generation,
            terminal_state=terminal_state,
            action_outcome=outcome,
            safe_message=message,
        )
