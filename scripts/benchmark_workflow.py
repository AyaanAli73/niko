"""Performance benchmark for Part 9.2 planning, validation, and sequential orchestration."""

from __future__ import annotations

import json
import sys
import time
from typing import Any

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.models import AgentJob
from jarvis_lite.agent.plan_schema import PlanStep
from jarvis_lite.agent.planner import MultiStepPlanner
from jarvis_lite.agent.workflow import WorkflowExecutor
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.tools.registry import ToolRegistry


def main() -> int:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    planner = MultiStepPlanner(config=cfg, tool_registry=reg)

    samples = [
        "Open Chrome, search YouTube for Tom and Jerry, and play the first video",
        'Open Notepad and type "Hello Jarvis"',
        "Open Calculator",
    ]

    t0 = time.perf_counter()
    for _ in range(50):
        for s in samples:
            planner.plan(s, job_id="bench")
    plan_ms = ((time.perf_counter() - t0) * 1000.0) / (50 * len(samples))

    ctrl = AgentController(config=cfg)
    wf = WorkflowExecutor(config=cfg, controller=ctrl, tool_registry=reg)

    def _fast_dispatch(step: PlanStep, _args: dict[str, Any], job: AgentJob) -> ActionResult:
        return ActionResult(
            request_id=f"{job.request_id}_{step.step_id}",
            tool_id=step.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message="ok",
        )

    t1 = time.perf_counter()
    for _ in range(25):
        wf.execute_instruction(samples[0], dispatch_step_fn=_fast_dispatch, confirm_fn=lambda _p, _j: True)
    wf_ms = ((time.perf_counter() - t1) * 1000.0) / 25.0

    print(
        json.dumps(
            {
                "avg_deterministic_plan_validate_ms": round(plan_ms, 3),
                "avg_3step_workflow_orchestration_ms": round(wf_ms, 3),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
