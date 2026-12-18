"""End-to-end synthetic job lifecycle smoke test (Part 9.1)."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
)


def run_job_smoke() -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    sinks: list[str] = []

    res = ctrl.run_typed_job(
        request_id="req-job-1",
        session_id="s1",
        user_text="Open Notepad",
        plan_fn=lambda _j: {"tool_id": "apps.launch", "requires_confirmation": False, "requires_desktop_input": True},
        execute_fn=lambda j: (
            sinks.append(j.job_id),
            ActionResult(
                request_id=j.request_id,
                tool_id="apps.launch",
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.VERIFIED,
                safe_message="Notepad launched.",
            ),
        )[1],
        verify_fn=lambda _j, r: (r.outcome.value, r.safe_message),
        speak_fn=lambda _j, _m: "SPOKEN",
    )
    return {
        "status": "PASSED" if (res.terminal_state.value == "COMPLETED" and res.action_outcome == "VERIFIED" and len(sinks) == 1) else "FAILED",
        "result": res.to_safe_dict(),
        "controller_state": ctrl.state.value,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Part 9.1 typed job smoke test.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    payload = run_job_smoke()
    print(json.dumps(payload, indent=2) if args.json else f"Agent Job Smoke: {payload['status']}")
    return 0 if payload["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
