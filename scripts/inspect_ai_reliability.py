"""Read-only AI reliability & capability restriction inspector (never loads model or runs tools)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.evaluation.dialogue_evaluator import detect_part_5_4_context_engine  # noqa: E402
from jarvis_lite.brain.evaluation.reliability_policy import evaluate_reliability_policies  # noqa: E402
from jarvis_lite.brain.evaluation.report_builder import load_latest_quality_report  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect JARVIS Lite Phase 05 capability reliability policies.")
    parser.add_argument("--status", action="store_true", help="Show summary status and latest report.")
    parser.add_argument("--policies", action="store_true", help="Show evaluated domain/locale policy rules.")
    parser.add_argument("--disabled-paths", action="store_true", help="List disabled/restricted model paths.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    snap = ConfigurationManager(project_root=root).load()
    cfg = snap.config
    p54 = detect_part_5_4_context_engine()
    latest = load_latest_quality_report(root)

    if latest and isinstance(latest.get("reliability_assessment"), dict):
        rel = latest["reliability_assessment"]
    else:
        rel = evaluate_reliability_policies(
            config=cfg,
            hybrid_outcomes=[],
            part_5_4_implemented=bool(p54["part_5_4_implemented"]),
        )

    out: dict[str, Any] = {
        "effective_profile": snap.effective_profile,
        "planner_enabled": cfg.ai.planner.enabled,
        "execution_mode": cfg.ai.planner.execution_mode,
        "configured_disabled_routes": list(cfg.ai.evaluation.disabled_model_routes),
        "part_5_4_status": p54,
        "overall_recommendation": rel.get("overall_recommendation"),
        "latest_quality_report_present": latest is not None,
        "latest_quality_status": latest.get("overall_status") if latest else None,
    }
    if args.policies or (not args.disabled_paths and not args.status):
        out["policies"] = rel.get("decisions", [])
    if args.disabled_paths:
        out["disabled_unreliable_paths"] = rel.get("disabled_unreliable_paths", [])
        out["verification_pending_paths"] = rel.get("verification_pending_paths", [])

    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(f"Planner Enabled : {out['planner_enabled']} (mode={out['execution_mode']})")
        print(f"Recommendation  : {out['overall_recommendation']}")
        print(f"Part 5.4 Status : {p54['prerequisite_status']}")
        print(f"Disabled Routes : {out['configured_disabled_routes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
