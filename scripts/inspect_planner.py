"""Read-only diagnostic inspector for Phase 05 Part 5.3 structured AI planner state and policies."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.local_model.inference_service import LocalModelService  # noqa: E402
from jarvis_lite.brain.planning.action_schema import build_proposal_json_schema  # noqa: E402
from jarvis_lite.brain.planning.diagnostics import inspect_planner_readiness  # noqa: E402
from jarvis_lite.brain.planning.structured_generation import probe_structured_generation  # noqa: E402
from jarvis_lite.brain.planning.tool_catalog import EXCLUDED_AI_CATEGORIES  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect JARVIS Lite Part 5.3 AI Planner state.")
    parser.add_argument("--status", action="store_true", help="Show read-only planner readiness status.")
    parser.add_argument("--schema", action="store_true", help="Show the compact AIProposal JSON Schema.")
    parser.add_argument(
        "--runtime-capabilities",
        action="store_true",
        help="Run a harmless live probe against llama-server verifying strict json_schema support.",
    )
    parser.add_argument("--policies", action="store_true", help="Inspect Part 5.3 safety & execution precedence policies.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    snap = ConfigurationManager(project_root=root).load()
    cfg = snap.config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    svc = LocalModelService(config=cfg, project_root=root, effective_profile=snap.effective_profile)

    payload: dict[str, Any] = {}
    if args.schema:
        payload = {"schema_version": 1, "proposal_json_schema": build_proposal_json_schema(("apps.open", "audio.set_volume"))}
    elif args.policies:
        pl = cfg.ai.planner
        payload = {
            "precedence_rule": "automatic_action_execution=false always; [ai.planner].enabled=false or execution_mode=preview_only -> preview_only; confirm_each_action requires constrained generation + bound user confirmation.",
            "planner_config": pl.__dict__,
            "excluded_categories": sorted(c.value for c in EXCLUDED_AI_CATEGORIES),
        }
    elif args.runtime_capabilities:
        try:
            rt_ver = "b13171"
            probe = probe_structured_generation(svc, runtime_version=rt_ver)
            payload = probe.to_dict()
        finally:
            svc.unload()
    else:
        payload = inspect_planner_readiness(config=cfg, tool_registry=treg, model_service=svc)

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
