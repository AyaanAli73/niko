"""Controlled synthetic smoke test for Part 9.2 WorkflowExecutor."""

from __future__ import annotations

import json
import sys
from typing import Any

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.models import AgentJob
from jarvis_lite.agent.plan_schema import PlanStep
from jarvis_lite.agent.workflow import WorkflowExecutor
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.tools.registry import ToolRegistry


def main() -> int:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    ctrl = AgentController(config=cfg)
    wf = WorkflowExecutor(config=cfg, controller=ctrl, tool_registry=reg)

    def _synthetic_dispatch(step: PlanStep, resolved_args: dict[str, Any], job: AgentJob) -> ActionResult:
        return ActionResult(
            request_id=f"{job.request_id}_{step.step_id}",
            tool_id=step.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Synthetic verified execution of {step.tool_id}.",
            observed_state={"title": "Tom and Jerry", "url": "https://example.invalid/watch?v=1"},
        )

    res = wf.execute_instruction(
        "Open Chrome, search YouTube for Tom and Jerry, and play the first video",
        dispatch_step_fn=_synthetic_dispatch,
        confirm_fn=lambda _plan, _job: True,
    )
    print(json.dumps(res.to_dict(), indent=2, ensure_ascii=False))
    return 0 if res.status.value == "SUCCESS" and res.completed_steps == 3 else 1


if __name__ == "__main__":
    sys.exit(main())
