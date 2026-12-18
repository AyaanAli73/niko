"""Monotonic time budget tracker for multi-step workflows (Phase 09 Part 9.2)."""

from __future__ import annotations

import time
from collections.abc import Callable

from jarvis_lite.agent.errors import AgentError


class WorkflowBudgetTracker:
    """Enforces planning, execution, step, and overall job monotonic deadlines."""

    def __init__(
        self,
        *,
        execution_timeout_seconds: float = 60.0,
        job_lifetime_seconds: float = 180.0,
        planning_timeout_seconds: float = 30.0,
        step_timeout_seconds: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
        started_at_monotonic: float | None = None,
    ) -> None:
        self._clock = clock
        self._started = started_at_monotonic if started_at_monotonic is not None else clock()
        self._execution_started: float | None = None
        self._execution_timeout = min(max(1.0, float(execution_timeout_seconds)), 60.0)
        self._job_timeout = min(max(1.0, float(job_lifetime_seconds)), 180.0)
        self._planning_timeout = min(max(1.0, float(planning_timeout_seconds)), 30.0)
        self._step_timeout = min(max(1.0, float(step_timeout_seconds)), 15.0)
        self._job_deadline = self._started + self._job_timeout
        self._planning_deadline = self._started + self._planning_timeout

    def start_execution(self) -> None:
        if self._execution_started is None:
            self._execution_started = self._clock()

    def elapsed_total_ms(self) -> float:
        return round((self._clock() - self._started) * 1000.0, 2)

    def remaining_job_seconds(self) -> float:
        return max(0.0, self._job_deadline - self._clock())

    def remaining_planning_seconds(self) -> float:
        return min(self.remaining_job_seconds(), max(0.0, self._planning_deadline - self._clock()))

    def remaining_execution_seconds(self) -> float:
        if self._execution_started is None:
            return min(self.remaining_job_seconds(), self._execution_timeout)
        exec_deadline = self._execution_started + self._execution_timeout
        return min(self.remaining_job_seconds(), max(0.0, exec_deadline - self._clock()))

    def check_planning_budget(self) -> None:
        if self.remaining_job_seconds() <= 0.0:
            raise AgentError("JOB_TIMEOUT", "Overall job lifetime budget (180s) exhausted.")
        if self.remaining_planning_seconds() <= 0.0:
            raise AgentError("PLANNING_TIMEOUT", "Planning time budget (30s) exhausted.")

    def check_execution_budget(self) -> None:
        if self.remaining_job_seconds() <= 0.0:
            raise AgentError("JOB_TIMEOUT", "Overall job lifetime budget (180s) exhausted.")
        if self.remaining_execution_seconds() <= 0.0:
            raise AgentError("WORKFLOW_TIMEOUT", "Workflow execution time budget (60s) exhausted.")

    def next_step_timeout_seconds(self, requested_step_timeout: float) -> float:
        self.check_execution_budget()
        rem = self.remaining_execution_seconds()
        return max(0.05, min(float(requested_step_timeout), self._step_timeout, rem))
