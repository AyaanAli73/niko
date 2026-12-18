"""Canonical execution facade bridging AgentController to ToolExecutor (Phase 09 Part 9.1)."""

from __future__ import annotations

import time
from typing import Any, Callable

from jarvis_lite.agent.emergency_stop import AgentEmergencyStopCoordinator
from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.input_ownership import DesktopInputOwnershipService, InputOwnershipLease
from jarvis_lite.agent.models import AgentJob
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus


class AgentExecutionFacade:
    """Executes single validated actions via canonical ToolExecutor with exclusive input lease."""

    def __init__(
        self,
        *,
        tool_executor: Any,
        input_ownership: DesktopInputOwnershipService,
        emergency_stop: AgentEmergencyStopCoordinator,
    ) -> None:
        self._tool_executor = tool_executor
        self._ownership = input_ownership
        self._estop = emergency_stop

    def execute_action(
        self,
        *,
        job: AgentJob,
        dispatch_fn: Callable[[], ActionResult],
        requires_desktop_input: bool = True,
        cleanup_fn: Callable[[], bool] | None = None,
    ) -> ActionResult:
        """Acquire ownership if needed, validate emergency stop/deadline/cancel, & dispatch once."""
        if self._estop.is_latched:
            raise AgentError("EMERGENCY_STOP_ACTIVE", "Execution rejected: emergency stop is active.")
        if job.cancel_event.is_set():
            raise AgentError("CANCELLED", "Execution cancelled before dispatch.")
        if time.monotonic() > job.execution_deadline_monotonic or time.monotonic() > job.deadline_monotonic:
            raise AgentError("JOB_TIMEOUT", "Job execution deadline exceeded before dispatch.")

        lease: InputOwnershipLease | None = None
        if requires_desktop_input:
            lease = self._ownership.acquire(
                job_id=job.job_id,
                request_generation=job.generation,
                allowed_operation_scope=job.selected_action.get("tool_id", "desktop_input")
                if job.selected_action
                else "desktop_input",
            )

        cleanup_ok = True
        try:
            if self._estop.is_latched:
                raise AgentError("EMERGENCY_STOP_ACTIVE", "Emergency stop triggered before dispatch.")
            if job.cancel_event.is_set():
                raise AgentError("CANCELLED", "Job cancelled before dispatch.")

            result = dispatch_fn()
            return result
        except AgentError:
            raise
        except Exception as exc:  # noqa: BLE001
            return ActionResult(
                request_id=job.request_id,
                tool_id=str((job.selected_action or {}).get("tool_id", "agent.action")),
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.FAILED,
                safe_message=f"Execution error: {exc}",
                error_code="FAILED",
                side_effect_possible=True,
            )
        finally:
            if cleanup_fn is not None:
                try:
                    cleanup_ok = bool(cleanup_fn())
                except Exception:  # noqa: BLE001
                    cleanup_ok = False
            if lease is not None:
                self._ownership.release(
                    lease,
                    cleanup_verified=cleanup_ok,
                    reason="" if cleanup_ok else "Owned worker or input cleanup failed.",
                )
