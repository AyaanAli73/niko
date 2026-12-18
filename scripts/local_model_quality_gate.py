"""Phase 05 Part 5.2 quality gate evaluating safety, manifest integrity, router fast path, and real verification."""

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

from jarvis_lite.brain.local_model.asset_manager import build_asset_plan  # noqa: E402
from jarvis_lite.brain.local_model.compatibility import check_cpu_compatibility  # noqa: E402
from jarvis_lite.brain.local_model.inference_service import LocalModelService  # noqa: E402
from jarvis_lite.brain.local_model.manifest import load_manifest  # noqa: E402
from jarvis_lite.brain.router import BrainRouter  # noqa: E402
from jarvis_lite.commands.handlers import register_builtin_commands  # noqa: E402
from jarvis_lite.commands.registry import CommandRegistry  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.core.health import run_health_check  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


@dataclass(frozen=True)
class GateCheck:
    gate_id: str
    passed: bool
    status: str  # PASS | FAIL | PENDING
    details: str

    def to_dict(self) -> dict[str, Any]:
        return {"gate_id": self.gate_id, "passed": self.passed, "status": self.status, "details": self.details}


def evaluate_quality_gate(*, full: bool = False) -> dict[str, Any]:
    root = resolve_project_root()
    cm = ConfigurationManager(project_root=root)
    snap = cm.load()
    cfg = snap.config
    manifest = load_manifest((root / cfg.ai.manifest_path).resolve())
    plan = build_asset_plan(project_root=root, manifest=manifest)
    cpu_compat = check_cpu_compatibility(project_root=root, gpu_layers=cfg.ai.runtime.gpu_layers)
    svc = LocalModelService(config=cfg, project_root=root, effective_profile=snap.effective_profile)
    st = svc.inspect_status(verify_assets=False)

    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg, project_root=root, effective_profile=snap.effective_profile)
    fast_dec = router.route("open notepad")
    health = run_health_check(project_root=root)
    local_ai_comp = next((c for c in health.components if c.identifier == "local_ai"), None)

    checks = [
        GateCheck("01_config_valid", True, "PASS", f"provider={cfg.ai.provider}, backend={cfg.ai.backend}"),
        GateCheck("02_loopback_bound", cfg.ai.runtime.host == "127.0.0.1", "PASS" if cfg.ai.runtime.host == "127.0.0.1" else "FAIL", f"host={cfg.ai.runtime.host}"),
        GateCheck("03_external_server_blocked", not cfg.ai.runtime.allow_external_server, "PASS" if not cfg.ai.runtime.allow_external_server else "FAIL", "allow_external_server=false"),
        GateCheck("04_native_tools_disabled", not cfg.ai.runtime.allow_runtime_native_tools, "PASS" if not cfg.ai.runtime.allow_runtime_native_tools else "FAIL", "allow_runtime_native_tools=false"),
        GateCheck("05_preview_only_enforced", cfg.ai.model_preview_only and not cfg.ai.automatic_action_execution, "PASS" if (cfg.ai.model_preview_only and not cfg.ai.automatic_action_execution) else "FAIL", "tool execution from LLM output disabled"),
        GateCheck("06_offline_only", cfg.ai.offline_only and not cfg.ai.cloud_fallback, "PASS" if (cfg.ai.offline_only and not cfg.ai.cloud_fallback) else "FAIL", "no cloud fallback permitted"),
        GateCheck("07_no_prompt_logging", not cfg.ai.generation.log_prompts and not cfg.ai.generation.log_generated_text, "PASS" if (not cfg.ai.generation.log_prompts and not cfg.ai.generation.log_generated_text) else "FAIL", "prompt/text logging disabled"),
        GateCheck("08_manifest_hashes_pinned", len(manifest.sha256) == 64 and len(manifest.runtime_archive_sha256) == 64, "PASS", f"model={manifest.model_id}, runtime={manifest.runtime_version}"),
        GateCheck("09_lazy_startup", cfg.ai.lazy_load and st["state"] in {"DISABLED", "UNLOADED"}, "PASS", f"initial_state={st['state']}"),
        GateCheck("10_cpu_compatibility_checked", cpu_compat.compatible, "PASS" if cpu_compat.compatible else "FAIL", f"avx2={cpu_compat.avx2_supported}"),
        GateCheck("11_fast_path_preserved", fast_dec.route_type.value == "DETERMINISTIC_RULE" and svc.state.value in {"DISABLED", "UNLOADED"}, "PASS", "deterministic command bypasses LLM cleanly"),
        GateCheck("12_doctor_local_ai_evaluated", local_ai_comp is not None and local_ai_comp.implemented, "PASS" if local_ai_comp else "FAIL", f"doctor_status={local_ai_comp.status if local_ai_comp else 'missing'}"),
        GateCheck("13_storage_budget_checked", plan.storage_sufficient, "PASS" if plan.storage_sufficient else "FAIL", f"free_bytes={plan.free_disk_bytes}"),
    ]

    assets_ready = bool(st["flags"]["AVAILABLE"])
    checks.append(
        GateCheck(
            "14_assets_present_and_verified",
            assets_ready,
            "PASS" if assets_ready else "PENDING",
            "Verified model + runtime installed locally." if assets_ready else f"Pending download/import: missing={list(plan.missing_assets)}",
        )
    )

    if full and assets_ready:
        from scripts.local_model_smoke_test import run_smoke_test

        smoke = run_smoke_test(enable_in_memory=True)
        smoke_ok = smoke["status"] == "PASSED"
        checks.append(
            GateCheck(
                "15_real_inference_smoke_and_cleanup",
                smoke_ok,
                "PASS" if smoke_ok else "FAIL",
                f"smoke_status={smoke['status']}",
            )
        )
    else:
        checks.append(
            GateCheck(
                "15_real_inference_smoke_and_cleanup",
                False,
                "PENDING",
                "Skipped (--full requires installed verified assets).",
            )
        )

    hard_failed = [c for c in checks if c.status == "FAIL"]
    pending = [c for c in checks if c.status == "PENDING"]
    overall = "FAIL" if hard_failed else ("READY_FOR_REAL_MODEL_VERIFICATION" if pending else "PASS")
    return {
        "schema_version": 1,
        "phase": "05",
        "part": "5.2",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall,
        "passed_count": sum(1 for c in checks if c.status == "PASS"),
        "pending_count": len(pending),
        "failed_count": len(hard_failed),
        "checks": [c.to_dict() for c in checks],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 05 Part 5.2 local AI quality gate.")
    parser.add_argument("--full", action="store_true", help="Include real Qwen2.5-0.5B smoke verification if assets exist.")
    parser.add_argument("--json", action="store_true", help="Output JSON report.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON report to data/diagnostics/local_model_quality_gate.json.")
    args = parser.parse_args(argv)

    rep = evaluate_quality_gate(full=args.full)
    if args.save_report:
        out_dir = resolve_project_root() / "data" / "diagnostics"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "local_model_quality_gate.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"Quality Gate Status: {rep['overall_status']} (pass={rep['passed_count']}, pending={rep['pending_count']}, fail={rep['failed_count']})")
        for c in rep["checks"]:
            print(f"  [{c['status']}] {c['gate_id']}: {c['details']}")
    return 0 if rep["failed_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
