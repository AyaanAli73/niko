"""Cancellation & emergency-stop smoke test (Part 9.1)."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.config.manager import ConfigurationManager


def run_cancel_smoke() -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    sinks: list[int] = []

    def _plan_and_cancel(job):
        ctrl.cancel_current_job("User cancelled before execution")
        return {"tool_id": "apps.launch"}

    res = ctrl.run_typed_job(
        request_id="req-can-1",
        session_id="s1",
        user_text="Open Chrome",
        plan_fn=_plan_and_cancel,
        execute_fn=lambda j: (sinks.append(1), None)[1],  # type: ignore[return-value]
    )
    estop = ctrl.trigger_emergency_stop("Smoke emergency stop")
    reset_ok = ctrl.reset_emergency_stop(explicit_approval=True)
    return {
        "status": "PASSED" if (res.terminal_state.value == "CANCELLED" and len(sinks) == 0 and estop["latched"] and reset_ok["reset"]) else "FAILED",
        "mutations_executed": len(sinks),
        "emergency_stop_latency_ms": estop["signaling_latency_ms"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Part 9.1 cancellation & emergency-stop test.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    payload = run_cancel_smoke()
    print(json.dumps(payload, indent=2) if args.json else f"Agent Cancellation Smoke: {payload['status']}")
    return 0 if payload["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
