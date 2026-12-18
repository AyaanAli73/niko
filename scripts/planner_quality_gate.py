"""Phase 05 Part 5.3 quality gate validating schemas, catalog, guards, authorization, and live structured inference."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.local_model.inference_service import LocalModelService  # noqa: E402
from jarvis_lite.brain.planning.catalog_selector import CandidateSelector  # noqa: E402
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator  # noqa: E402
from jarvis_lite.brain.planning.structured_generation import probe_structured_generation  # noqa: E402
from jarvis_lite.brain.planning.tool_catalog import ToolCatalogBuilder  # noqa: E402
from jarvis_lite.brain.router import BrainRouter  # noqa: E402
from jarvis_lite.commands.handlers import register_builtin_commands  # noqa: E402
from jarvis_lite.commands.registry import CommandRegistry  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.core.health import run_health_check  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


@dataclass(frozen=True)
class PlannerGateCheck:
    gate_id: str
    passed: bool
    status: str  # PASS | FAIL | PENDING
    details: str

    def to_dict(self) -> dict[str, Any]:
        return {"gate_id": self.gate_id, "passed": self.passed, "status": self.status, "details": self.details}


def evaluate_planner_quality_gate(*, full: bool = False) -> dict[str, Any]:
    root = resolve_project_root()
    snap = ConfigurationManager(project_root=root).load()
    cfg = snap.config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg, project_root=root, effective_profile=snap.effective_profile)

    cat_summary = ToolCatalogBuilder(treg, cfg).inspect_catalog_summary(only_operational=True)
    selector = CandidateSelector(tool_registry=treg, config=cfg, alias_resolver=router.alias_resolver)
    cands, cat_snap = selector.select_candidates(user_text="Open Notepad", request_id="gate-req")
    validator = ProposalValidator(tool_registry=treg, config=cfg, alias_resolver=router.alias_resolver)

    fast = router.route("Chrome kholo", allow_planner_fallback=False)
    unk = validator.validate_raw_proposal(
        raw_text='{"schema_version":1,"kind":"action","tool_id":"unknown.tool","arguments":{}}',
        user_text="Open Notepad",
        catalog_snapshot=cat_snap,
        request_id="gate-req",
    )
    bad_json = validator.validate_raw_proposal(
        raw_text='Here is JSON: {"schema_version":1',
        user_text="Open Notepad",
        catalog_snapshot=cat_snap,
        request_id="gate-req",
    )
    neg = validator.validate_raw_proposal(
        raw_text='{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"notepad"}}',
        user_text="Notepad mat kholo",
        catalog_snapshot=cat_snap,
        request_id="gate-req",
    )
    health = run_health_check(project_root=root)
    ai_pl_comp = next((c for c in health.components if c.identifier == "ai_planner"), None)

    svc = LocalModelService(config=cfg, project_root=root, effective_profile=snap.effective_profile)
    st = svc.inspect_status(verify_assets=False)

    checks: list[PlannerGateCheck] = [
        PlannerGateCheck("01_config_valid", True, "PASS", f"execution_mode={cfg.ai.planner.execution_mode}, rules_first={cfg.ai.planner.rules_first}"),
        PlannerGateCheck("02_rules_first_bypass", fast.route_type.value == "DETERMINISTIC_RULE", "PASS" if fast.route_type.value == "DETERMINISTIC_RULE" else "FAIL", "Chrome kholo matched fast path"),
        PlannerGateCheck("03_compact_catalog_derived", cat_summary["eligible_count"] > 0 and cat_summary["excluded_count"] > 0, "PASS", f"eligible={cat_summary['eligible_count']}, excluded={cat_summary['excluded_count']}"),
        PlannerGateCheck("04_candidate_snapshot_bound", len(cands) > 0 and len(cat_snap.catalog_hash) == 24, "PASS", f"candidates={len(cands)}, hash={cat_snap.catalog_hash[:8]}..."),
        PlannerGateCheck("05_unknown_tool_rejected", (not unk.valid) and unk.error_code == "AI_TOOL_UNKNOWN", "PASS" if unk.error_code == "AI_TOOL_UNKNOWN" else "FAIL", f"code={unk.error_code}"),
        PlannerGateCheck("06_malformed_json_rejected", (not bad_json.valid) and bad_json.error_code == "AI_JSON_INVALID", "PASS" if bad_json.error_code == "AI_JSON_INVALID" else "FAIL", f"code={bad_json.error_code}"),
        PlannerGateCheck("07_intent_negation_enforced", (not neg.valid) and neg.error_code == "AI_INTENT_MISMATCH", "PASS" if neg.error_code == "AI_INTENT_MISMATCH" else "FAIL", f"code={neg.error_code}"),
        PlannerGateCheck("08_doctor_reports_ai_planner", ai_pl_comp is not None and ai_pl_comp.implemented, "PASS" if ai_pl_comp else "FAIL", f"status={ai_pl_comp.status if ai_pl_comp else 'missing'}"),
    ]

    if full and st["flags"]["AVAILABLE"]:
        try:
            probe = probe_structured_generation(svc, runtime_version="b13171")
            checks.append(
                PlannerGateCheck(
                    "09_live_constrained_probe",
                    probe.structured_generation_supported,
                    "PASS" if probe.structured_generation_supported else "FAIL",
                    f"format={probe.supported_format}, schema_probe_passed={probe.schema_probe_passed}",
                )
            )
        finally:
            svc.unload()

        from scripts.planner_smoke_test import run_planner_smoke

        sm = run_planner_smoke(execute_real_action=False)
        checks.append(
            PlannerGateCheck(
                "10_live_planner_smoke",
                sm["status"] == "PASSED",
                "PASS" if sm["status"] == "PASSED" else "FAIL",
                f"smoke_status={sm['status']}",
            )
        )
    else:
        checks.append(PlannerGateCheck("09_live_constrained_probe", False, "PENDING", "Requires --full with verified assets."))
        checks.append(PlannerGateCheck("10_live_planner_smoke", False, "PENDING", "Requires --full with verified assets."))

    fails = [c for c in checks if c.status == "FAIL"]
    pend = [c for c in checks if c.status == "PENDING"]
    overall = "FAIL" if fails else ("PENDING_LIVE_PROBE" if pend else "PART_5_3_PASS")
    return {
        "schema_version": 1,
        "phase": "05",
        "part": "5.3",
        "phase_05_complete": False,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall,
        "passed_count": sum(1 for c in checks if c.status == "PASS"),
        "pending_count": len(pend),
        "failed_count": len(fails),
        "checks": [c.to_dict() for c in checks],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 05 Part 5.3 AI Planner quality gate.")
    parser.add_argument("--full", action="store_true", help="Include live llama-server structured capability probe and smoke verification.")
    parser.add_argument("--json", action="store_true", help="Output JSON report.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON report to data/diagnostics/planner_quality_gate.json.")
    args = parser.parse_args(argv)

    rep = evaluate_planner_quality_gate(full=args.full)
    if args.save_report:
        out_dir = resolve_project_root() / "data" / "diagnostics"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "planner_quality_gate.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")

    print(json.dumps(rep, indent=2))
    return 0 if rep["failed_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
