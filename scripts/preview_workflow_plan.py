"""Developer CLI to preview a multi-step workflow plan without executing it (Part 9.2)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.agent.planner import MultiStepPlanner
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Preview JARVIS Lite Part 9.2 multi-step plan (read-only).")
    parser.add_argument("instruction", help="Natural-language command to plan.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    args = parser.parse_args(argv)

    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    planner = MultiStepPlanner(config=cfg, tool_registry=reg)
    res = planner.plan(args.instruction, job_id="cli_preview")

    payload = {
        "status": res.status,
        "complexity": res.complexity.value,
        "planner_source": res.planner_source,
        "used_model": res.used_model,
        "fallback_required": res.fallback_required,
        "elapsed_ms": res.elapsed_ms,
        "error_code": res.error_code,
        "errors": list(res.errors),
        "plan": res.validated_plan.to_dict() if res.validated_plan else None,
    }
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"Status: {res.status} | Complexity: {res.complexity.value} | Source: {res.planner_source} | {res.elapsed_ms} ms")
        if res.validated_plan:
            for step in res.validated_plan.steps:
                print(f"  - [{step.step_id}] {step.tool_id} {step.arguments} (deps={list(step.depends_on)})")
        elif res.clarification_question:
            print(f"Clarification: {res.clarification_question}")
        elif res.unsupported_reason:
            print(f"Unsupported: {res.unsupported_reason}")
        elif res.errors:
            print(f"Errors: {'; '.join(res.errors)}")
    return 0 if res.status == "READY" else 1


if __name__ == "__main__":
    sys.exit(main())
