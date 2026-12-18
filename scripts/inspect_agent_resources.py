"""Read-only inspector for Part 9.1 input ownership, workers, and limits."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.config.manager import ConfigurationManager


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 9.1 agent resources & ownership.")
    parser.add_argument("--ownership", action="store_true")
    parser.add_argument("--workers", action="store_true")
    parser.add_argument("--limits", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    payload = {
        "input_ownership": ctrl.input_ownership.get_status(),
        "limits": {
            "active_execution_timeout_seconds": cfg.agent.active_execution_timeout_seconds,
            "max_job_wall_seconds": cfg.agent.max_job_wall_seconds,
            "max_recent_job_summaries": cfg.agent.max_recent_job_summaries,
            "max_event_queue_size": cfg.agent.events.max_queue_size,
        },
        "emergency_stop": ctrl.emergency_stop.get_status(),
    }
    print(json.dumps(payload, indent=2) if args.json else f"Ownership: {payload['input_ownership']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
