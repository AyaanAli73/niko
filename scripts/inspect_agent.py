"""Read-only inspector for Part 9.1 AgentController configuration & capabilities."""

from __future__ import annotations

import argparse
import json

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.config.manager import ConfigurationManager


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 9.1 AgentController.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--capabilities", action="store_true")
    parser.add_argument("--policies", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    ctrl = AgentController(config=cfg)
    payload = {
        "status": ctrl.get_status(),
        "policies": {
            "max_active_jobs": cfg.agent.max_active_jobs,
            "max_pending_jobs": cfg.agent.max_pending_jobs,
            "busy_policy": cfg.agent.busy_policy,
            "rules_first": cfg.agent.rules_first,
            "allow_automatic_model_execution": cfg.agent.allow_automatic_model_execution,
            "allow_general_multi_step_plans": cfg.agent.allow_general_multi_step_plans,
            "persist_job_history": cfg.agent.persist_job_history,
        },
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        st = payload["status"]
        print(f"Agent enabled={st['enabled']} state={st['state']} active_jobs={st['active_job_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
