"""Smoke test for Part 9.1 guarded AgentState transitions."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.models import AgentEventType
from jarvis_lite.agent.state import AgentState
from jarvis_lite.config.manager import ConfigurationManager


def run_smoke() -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    job = ctrl.admit_job(
        request_id="req-fsm-1",
        session_id="s1",
        input_source="CLI_INTERACTIVE",
        original_request="Open Chrome",
    )
    ctrl.apply_event(
        job_id=job.job_id,
        job_generation=job.generation,
        event_type=AgentEventType.EXECUTION_STARTED,
        target_state=AgentState.EXECUTING,
    )
    illegal_blocked = False
    try:
        ctrl.apply_event(
            job_id=job.job_id,
            job_generation=job.generation,
            event_type=AgentEventType.CAPTURE_STARTED,
            target_state=AgentState.LISTENING,
        )
    except AgentError as exc:
        illegal_blocked = exc.code == "ILLEGAL_TRANSITION"

    ctrl.apply_event(
        job_id=job.job_id,
        job_generation=job.generation,
        event_type=AgentEventType.EXECUTION_FINISHED,
        target_state=AgentState.VERIFYING,
    )
    res = ctrl.finalize_job(
        job_id=job.job_id,
        job_generation=job.generation,
        terminal_state=AgentState.COMPLETED,
        action_outcome="VERIFIED",
        verification_status="VERIFIED",
    )
    return {
        "status": "PASSED" if (illegal_blocked and ctrl.state == AgentState.IDLE and res.terminal_state == AgentState.COMPLETED) else "FAILED",
        "illegal_transition_blocked": illegal_blocked,
        "final_controller_state": ctrl.state.value,
        "transition_count": len(job.transitions),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Part 9.1 state-machine smoke test.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    payload = run_smoke()
    print(json.dumps(payload, indent=2) if args.json else f"Agent State Smoke: {payload['status']}")
    return 0 if payload["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
