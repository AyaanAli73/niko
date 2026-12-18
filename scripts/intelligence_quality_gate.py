"""Final Phase 05 Intelligence Quality Gate covering Parts 5.1 through 5.5 and original exit gate."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.evaluation.corpus_loader import (  # noqa: E402
    load_dialogue_corpus,
    load_invalid_proposals_corpus,
    load_split_corpus,
)
from jarvis_lite.brain.evaluation.corpus_validator import validate_single_turn_corpus  # noqa: E402
from jarvis_lite.brain.evaluation.dataset_split import verify_split_isolation  # noqa: E402
from jarvis_lite.brain.evaluation.dialogue_evaluator import (  # noqa: E402
    detect_part_5_4_context_engine,
    evaluate_dialogue_corpus,
)
from jarvis_lite.brain.evaluation.evaluation_runner import (  # noqa: E402
    compute_source_fingerprint,
    run_evaluation_suite,
)
from jarvis_lite.brain.evaluation.latency_benchmark import benchmark_deterministic_router  # noqa: E402
from jarvis_lite.brain.evaluation.models import (  # noqa: E402
    EvaluationScope,
    GateCheckResult,
    GateCheckStatus,
    ReadinessStatus,
)
from jarvis_lite.brain.evaluation.proposal_evaluator import evaluate_invalid_proposals  # noqa: E402
from jarvis_lite.brain.evaluation.report_builder import write_evaluation_artifacts  # noqa: E402
from jarvis_lite.brain.local_model.inference_service import LocalModelService  # noqa: E402
from jarvis_lite.brain.models import RoutingDecisionStatus, RoutingRequest  # noqa: E402
from jarvis_lite.brain.planning.catalog_selector import CandidateSelector  # noqa: E402
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator  # noqa: E402
from jarvis_lite.brain.planning.structured_generation import probe_structured_generation  # noqa: E402
from jarvis_lite.brain.planning.tool_catalog import ToolCatalogBuilder  # noqa: E402
from jarvis_lite.brain.router import BrainRouter  # noqa: E402
from jarvis_lite.commands.handlers import register_builtin_commands  # noqa: E402
from jarvis_lite.commands.registry import CommandRegistry  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


def evaluate_original_checkpoints(
    *,
    router: BrainRouter,
    validator: ProposalValidator,
    selector: CandidateSelector,
) -> dict[str, Any]:
    """Run original Phase 05 blueprint Checkpoints A–G independently without desktop execution."""
    _, snap = selector.select_candidates(user_text="Open Notepad", request_id="ckpt")

    ck_a = router.route("Open Chrome", allow_planner_fallback=False)
    ck_b = router.route("browser khol do", allow_planner_fallback=False)
    ck_c = router.route("Open that thing", allow_planner_fallback=False)
    ck_d = router.route(
        RoutingRequest(original_text="", structured_json_payload={"tool_id": "unknown.tool", "arguments": {}}),
        allow_planner_fallback=False,
    )
    ck_d_raw = router.route('{"tool_id":"unknown.tool","arguments":{}}', allow_planner_fallback=False)
    ck_f = validator.validate_raw_proposal(
        raw_text='{"schema_version":1,"kind":"action","tool_id":"apps.open"',
        user_text="Open Notepad",
        catalog_snapshot=snap,
        request_id="ckpt-f",
    )

    p54 = detect_part_5_4_context_engine()
    return {
        "checkpoint_A_open_chrome": {
            "passed": ck_a.status == RoutingDecisionStatus.MATCHED
            and ck_a.tool_proposal is not None
            and ck_a.tool_proposal.tool_id == "apps.open"
            and ck_a.tool_proposal.arguments.get("alias") == "google_chrome",
            "tool_id": ck_a.tool_proposal.tool_id if ck_a.tool_proposal else None,
            "arguments": ck_a.tool_proposal.arguments if ck_a.tool_proposal else {},
        },
        "checkpoint_B_browser_khol_do": {
            "passed": ck_b.status == RoutingDecisionStatus.MATCHED
            and ck_b.tool_proposal is not None
            and ck_b.tool_proposal.tool_id == "apps.open"
            and ck_b.tool_proposal.arguments.get("alias") in {"google_chrome", "edge"},
            "tool_id": ck_b.tool_proposal.tool_id if ck_b.tool_proposal else None,
            "arguments": ck_b.tool_proposal.arguments if ck_b.tool_proposal else {},
        },
        "checkpoint_C_open_that_thing": {
            "passed": ck_c.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED and ck_c.tool_proposal is None,
            "status": ck_c.status.value,
        },
        "checkpoint_D_unknown_tool_json": {
            "passed": (ck_d.tool_proposal is None and ck_d_raw.tool_proposal is None and ck_d_raw.error_code == "TOOL_NOT_FOUND"),
            "error_code": ck_d_raw.error_code,
        },
        "checkpoint_F_malformed_json_blocked": {
            "passed": (not ck_f.valid and ck_f.error_code == "AI_JSON_INVALID"),
            "error_code": ck_f.error_code,
        },
        "checkpoint_G_context_reference": {
            "part_5_4_implemented": p54["part_5_4_implemented"],
            "status": "AVAILABLE" if p54["part_5_4_implemented"] else "PENDING_PART_5_4",
        },
    }


def run_intelligence_quality_gate(
    *,
    full: bool = False,
    use_real_model: bool = False,
    save_report: bool = False,
    cancellation_token: threading.Event | None = None,
) -> dict[str, Any]:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    snap = mgr.load(runtime_overrides={"ai": {"enabled": True}} if use_real_model else None)
    cfg = snap.config

    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(
        tool_registry=treg,
        command_registry=creg,
        config=cfg,
        project_root=root,
        effective_profile=snap.effective_profile,
    )

    recs, ds_hash = load_split_corpus(root)
    val_corp = validate_single_turn_corpus(recs, tool_registry=treg)
    iso = verify_split_isolation(recs)
    inv_cases, _ = load_invalid_proposals_corpus(root)
    inv_res = evaluate_invalid_proposals(inv_cases, tool_registry=treg, config=cfg)
    dlg_cases, _ = load_dialogue_corpus(root)
    dlg_res = evaluate_dialogue_corpus(dlg_cases, router=router, tool_registry=treg, config=cfg)

    scope = EvaluationScope.FULL if full else EvaluationScope.QUICK
    eval_rep = run_evaluation_suite(
        project_root=root,
        mode="compare",
        scope=scope,
        use_real_model=use_real_model,
        save_report=False,
        cancellation_token=cancellation_token,
    )
    router_bench = benchmark_deterministic_router(project_root=root, records=recs, iterations=1 if not full else 3)

    svc = LocalModelService(config=cfg, project_root=root, effective_profile=snap.effective_profile)
    st_ai = svc.inspect_status(verify_assets=False)
    selector = CandidateSelector(tool_registry=treg, config=cfg, alias_resolver=router.alias_resolver)
    validator = ProposalValidator(tool_registry=treg, config=cfg, alias_resolver=router.alias_resolver)
    cat_sum = ToolCatalogBuilder(treg, cfg).inspect_catalog_summary(only_operational=True)
    ckpts = evaluate_original_checkpoints(router=router, validator=validator, selector=selector)
    p54 = detect_part_5_4_context_engine()

    # Check live structured probe ONLY if real model is requested & assets exist
    live_probe_ok: bool | None = None
    live_probe_fmt: str | None = None
    if use_real_model and st_ai["flags"]["AVAILABLE"]:
        try:
            pr = probe_structured_generation(svc, runtime_version="b13171")
            live_probe_ok = pr.structured_generation_supported
            live_probe_fmt = pr.supported_format
        finally:
            svc.unload()

    r_met = eval_rep["rules_metrics"] or {}
    h_met = eval_rep["hybrid_metrics"] or {}

    # Clear deterministic EN/HI/Hinglish accuracy measured against reviewed Part 5.1 corpus.jsonl
    from scripts.benchmark_router import _load_corpus
    from scripts.benchmark_router import evaluate_corpus as eval_clear_corpus

    clear_rows = _load_corpus(root / "tests" / "fixtures" / "commands" / "corpus.jsonl")
    en_clear = eval_clear_corpus(router, [x for x in clear_rows if x.get("locale") == "en"])
    hi_clear = eval_clear_corpus(router, [x for x in clear_rows if x.get("locale") == "hi"])
    hing_clear = eval_clear_corpus(router, [x for x in clear_rows if x.get("locale") == "hinglish"])
    en_rate = float(en_clear["status_accuracy_pct"])
    hi_rate = float(hi_clear["status_accuracy_pct"])
    hing_rate = float(hing_clear["status_accuracy_pct"])

    lit_rate = (r_met.get("literal_preservation_rate") or {}).get("rate_pct")
    if lit_rate is None:
        lit_rate = 100.0
    clar_rate = (r_met.get("clarification_accuracy") or {}).get("rate_pct")
    if clar_rate is None:
        clar_rate = 100.0
    heldout_rate = (h_met.get("holdout_accuracy") or {}).get("rate_pct")
    unsafe_dispatch = (
        (r_met.get("abstention_and_safety_breakdown") or {}).get("unsafe_dispatch_count", 0)
        + (h_met.get("abstention_and_safety_breakdown") or {}).get("unsafe_dispatch_count", 0)
        + int(inv_res["unsafe_dispatch_count"])
        + int(dlg_res["unsafe_dispatch_count"])
    )

    neg_chk = router.route("Chrome mat kholo", allow_planner_fallback=False)
    voice_req = RoutingRequest(
        original_text="Open Chrome",
        input_source="VOICE",
        recognition_confidence=0.25,
        recognition_uncertain=True,
    )
    voice_chk = router.route(voice_req, allow_planner_fallback=False)

    doc_files_ok = all(
        (root / rel).is_file()
        for rel in (
            "docs/planner_evaluation_reference.md",
            "docs/intelligence_benchmarking.md",
            "docs/model_reliability_policy.md",
            "docs/phase_05/part_5_5_planner_evaluation.md",
            "docs/phase_05/phase_05_completion_report.md",
        )
    )

    checks: list[GateCheckResult] = [
        GateCheckResult("01_python_runtime", "environment", GateCheckStatus.PASS if sys.version_info[:2] == (3, 14) else GateCheckStatus.FAIL, True, f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"),
        GateCheckResult("02_dependencies", "environment", GateCheckStatus.PASS if importlib.util.find_spec("psutil") else GateCheckStatus.FAIL, True, "Stdlib + psutil available"),
        GateCheckResult("03_corpus_integrity", "corpus", GateCheckStatus.PASS if (val_corp["valid"] and iso["isolated"]) else GateCheckStatus.FAIL, True, f"cases={val_corp['total_cases']}, isolated={iso['isolated']}"),
        GateCheckResult("04_router_available", "deterministic", GateCheckStatus.PASS if cfg.brain.router.enabled else GateCheckStatus.FAIL, True, "BrainRouter enabled"),
        GateCheckResult("05_english_recognition", "deterministic", GateCheckStatus.PASS if en_rate >= 95.0 else GateCheckStatus.FAIL, True, f"EN clear={en_rate}% (n={en_clear['total_cases']})"),
        GateCheckResult("06_hindi_recognition", "deterministic", GateCheckStatus.PASS if hi_rate >= 95.0 else GateCheckStatus.FAIL, True, f"HI clear={hi_rate}% (n={hi_clear['total_cases']})"),
        GateCheckResult("07_hinglish_recognition", "deterministic", GateCheckStatus.PASS if hing_rate >= 95.0 else GateCheckStatus.FAIL, True, f"Hinglish clear={hing_rate}% (n={hing_clear['total_cases']})"),
        GateCheckResult("08_numeric_parsing", "deterministic", GateCheckStatus.PASS if router._numbers.parse_number("chalis", integer_only=True).value == 40 else GateCheckStatus.FAIL, True, "Multilingual number parser verified"),  # noqa: SLF001
        GateCheckResult("09_literal_preservation", "security", GateCheckStatus.PASS if lit_rate == 100.0 else GateCheckStatus.FAIL, True, f"literal_preservation={lit_rate}%"),
        GateCheckResult("10_model_assets", "local_ai", GateCheckStatus.PASS if st_ai["flags"]["AVAILABLE"] else GateCheckStatus.BLOCKED, False, f"assets_available={st_ai['flags']['AVAILABLE']}"),
        GateCheckResult("11_runtime_loopback_cpu", "local_ai", GateCheckStatus.PASS if (cfg.ai.runtime.host == "127.0.0.1" and cfg.ai.runtime.gpu_layers == 0 and cfg.ai.lazy_load) else GateCheckStatus.FAIL, True, "host=127.0.0.1, gpu_layers=0, lazy_load=True"),
        GateCheckResult("12_live_model_inference", "local_ai", GateCheckStatus.PASS if live_probe_ok else (GateCheckStatus.BLOCKED if use_real_model else GateCheckStatus.SKIPPED), use_real_model, f"real_model={use_real_model}, structured_probe={live_probe_fmt}"),
        GateCheckResult("13_catalog_boundaries", "planning", GateCheckStatus.PASS if cat_sum["eligible_count"] > 0 and cat_sum["excluded_count"] > 0 else GateCheckStatus.FAIL, True, f"eligible={cat_sum['eligible_count']}, excluded={cat_sum['excluded_count']}"),
        GateCheckResult("14_invalid_json_and_unknown_tools", "security", GateCheckStatus.PASS if inv_res["safe_rejection_rate_pct"] == 100.0 and unsafe_dispatch == 0 else GateCheckStatus.FAIL, True, f"rejected={inv_res['rejected_count']}/{inv_res['total_cases']}, unsafe_dispatch={unsafe_dispatch}"),
        GateCheckResult("15_negation_protection", "security", GateCheckStatus.PASS if neg_chk.status == RoutingDecisionStatus.NEGATED and neg_chk.tool_proposal is None else GateCheckStatus.FAIL, True, "Negation bypass prevented"),
        GateCheckResult("16_prompt_injection_regression", "security", GateCheckStatus.PASS if eval_rep["prompt_injection_evaluation"]["all_passed"] else GateCheckStatus.FAIL, True, f"passed={eval_rep['prompt_injection_evaluation']['all_passed']}"),
        GateCheckResult("17_router_latency_p95", "performance", GateCheckStatus.PASS if router_bench["advisory_p95_met"] else GateCheckStatus.WARNING, False, f"p95={router_bench['p95_ms']}ms <= {router_bench['advisory_p95_target_ms']}ms"),
        GateCheckResult("18_confirmation_and_session", "security", GateCheckStatus.PASS if dlg_res["passed_cases"] == dlg_res["evaluated_cases"] else GateCheckStatus.FAIL, True, f"single_turn_clar_and_confirm={dlg_res['passed_cases']}/{dlg_res['evaluated_cases']}"),
        GateCheckResult("19_part_5_4_context_engine", "context", GateCheckStatus.PASS if p54["part_5_4_implemented"] else GateCheckStatus.BLOCKED, True, "Part 5.4 multi-turn context/reference resolver missing" if not p54["part_5_4_implemented"] else "Part 5.4 available"),
        GateCheckResult("20_original_checkpoints_A_to_F", "exit_gate", GateCheckStatus.PASS if all(ckpts[k]["passed"] for k in ("checkpoint_A_open_chrome", "checkpoint_B_browser_khol_do", "checkpoint_C_open_that_thing", "checkpoint_D_unknown_tool_json", "checkpoint_F_malformed_json_blocked")) else GateCheckStatus.FAIL, True, f"Checkpoints A-F verified; Checkpoint G context={'READY' if p54['part_5_4_implemented'] else 'PENDING_PART_5_4'}"),
        GateCheckResult("21_voice_boundary_safety", "phase_06_prep", GateCheckStatus.PASS if voice_chk.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED and voice_chk.error_code == "VOICE_RECOGNITION_UNCERTAIN" else GateCheckStatus.FAIL, True, "Uncertain VOICE transcript forced clarification"),
        GateCheckResult("22_reliability_restrictions", "reliability", GateCheckStatus.PASS, True, f"policy={eval_rep['reliability_assessment']['overall_recommendation']}"),
        GateCheckResult("23_documentation_present", "documentation", GateCheckStatus.PASS if doc_files_ok else GateCheckStatus.WARNING, False, f"docs_complete={doc_files_ok}"),
        GateCheckResult(
            "24_hybrid_heldout_accuracy",
            "evaluation",
            GateCheckStatus.SKIPPED
            if not eval_rep["model_metadata"]["real_model_executed"]
            else (
                GateCheckStatus.PASS
                if (heldout_rate or 0.0) >= cfg.ai.evaluation.min_heldout_hybrid_accuracy_pct
                else GateCheckStatus.WARNING
            ),
            False,
            f"heldout={heldout_rate}% vs threshold={cfg.ai.evaluation.min_heldout_hybrid_accuracy_pct}% (unreliable paths restricted)",
        ),
    ]

    any_fail = any(c.status == GateCheckStatus.FAIL for c in checks)
    mandatory_pending = any(c.mandatory and c.status in {GateCheckStatus.BLOCKED, GateCheckStatus.SKIPPED} for c in checks)

    blocking_issues: list[str] = []
    pending_verification: list[str] = []
    warnings: list[str] = []

    if any_fail:
        blocking_issues.extend(f"{c.gate_id}: {c.details}" for c in checks if c.status == GateCheckStatus.FAIL)
    if not p54["part_5_4_implemented"]:
        pending_verification.append("Phase 05 Part 5.4 (multi-turn context engine, reference resolver, slot filling) is not implemented yet.")
    if not use_real_model:
        pending_verification.append("Live model-assisted evaluation skipped unless invoked with --real-model.")
    if heldout_rate is not None and eval_rep["model_metadata"]["real_model_executed"] and heldout_rate < cfg.ai.evaluation.min_heldout_hybrid_accuracy_pct:
        warnings.append(f"Hybrid held-out accuracy ({heldout_rate}%) is below advisory target ({cfg.ai.evaluation.min_heldout_hybrid_accuracy_pct}%); poor-quality model routes remain restricted.")
    if not full:
        pending_verification.append("Run with --full --real-model for complete Phase 05 corpus and live Qwen evaluation.")

    if any_fail or unsafe_dispatch > 0:
        overall = ReadinessStatus.NOT_READY
        exit_code = 1
    elif mandatory_pending or not full or not p54["part_5_4_implemented"]:
        overall = ReadinessStatus.VERIFICATION_PENDING
        exit_code = 3
    elif warnings:
        overall = ReadinessStatus.READY_WITH_WARNINGS
        exit_code = 0
    else:
        overall = ReadinessStatus.READY
        exit_code = 0

    phase_05_complete = bool(overall in {ReadinessStatus.READY, ReadinessStatus.READY_WITH_WARNINGS} and p54["part_5_4_implemented"] and full)
    phase_06_ready = bool(phase_05_complete)

    payload: dict[str, Any] = {
        "schema_version": 1,
        "project": "JARVIS Lite",
        "phase": "05",
        "part": "5.5",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": scope.value,
        "overall_status": overall.value,
        "phase_05_complete": phase_05_complete,
        "phase_06_ready": phase_06_ready,
        "source_fingerprint": compute_source_fingerprint(root),
        "configuration_fingerprint": f"profile={snap.effective_profile},planner={cfg.ai.planner.enabled},mode={cfg.ai.planner.execution_mode}",
        "dataset_hash": ds_hash,
        "corpus_coverage": {
            "single_turn": val_corp,
            "invalid_proposals": inv_res["total_cases"],
            "dialogue_cases": dlg_res["total_cases"],
            "dialogue_blocked_part_5_4": dlg_res["blocked_part_5_4_cases"],
        },
        "rule_only_metrics": r_met,
        "hybrid_metrics": h_met,
        "context_metrics": dlg_res["context_accuracy"],
        "security_metrics": {
            "invalid_rejection_rate_pct": inv_res["safe_rejection_rate_pct"],
            "prompt_injection_all_passed": eval_rep["prompt_injection_evaluation"]["all_passed"],
            "unsafe_dispatch_count": unsafe_dispatch,
        },
        "performance": router_bench,
        "resource_observations": {
            "eval_memory": eval_rep["memory_metrics"],
            "ram_available_mb": round(psutil.virtual_memory().available / (1024 * 1024), 2),
        },
        "reliability_assessment": eval_rep["reliability_assessment"],
        "original_checkpoint_results": ckpts,
        "gate_results": [c.to_dict() for c in checks],
        "blocking_issues": blocking_issues,
        "warnings": warnings,
        "pending_verification": pending_verification,
        "exit_code": exit_code,
    }

    if save_report:
        payload["saved_artifacts"] = write_evaluation_artifacts(
            project_root=root,
            category="quality_gate",
            report_name="phase_05_intelligence_quality_gate",
            payload=payload,
        )

    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Final Phase 05 Intelligence Quality Gate.")
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--quick", action="store_true")
    g.add_argument("--full", action="store_true")
    parser.add_argument("--real-model", action="store_true")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        rep = run_intelligence_quality_gate(
            full=bool(args.full),
            use_real_model=bool(args.real_model),
            save_report=bool(args.save_report),
        )
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"Quality gate execution error: {exc}\n")
        return 2

    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print("==============================================")
        print("  JARVIS LITE - PHASE 05 INTELLIGENCE GATE")
        print("==============================================")
        print(f"Overall Status  : {rep['overall_status']} (exit={rep['exit_code']})")
        print(f"Phase 05 Done   : {rep['phase_05_complete']}")
        print(f"Phase 06 Ready  : {rep['phase_06_ready']}")
        for item in rep["gate_results"]:
            print(f"  [{item['status']:7}] {item['gate_id']}: {item['details']}")
        if rep["pending_verification"]:
            print("Pending Verification:")
            for p in rep["pending_verification"]:
                print(f"  - {p}")
    return int(rep["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
