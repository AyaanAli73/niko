"""Benchmark Part 5.3 candidate selection, prompt building, structured generation, JSON parsing, validation & accuracy."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.local_model.inference_service import LocalModelService  # noqa: E402
from jarvis_lite.brain.planning import StructuredPlannerOrchestrator  # noqa: E402
from jarvis_lite.brain.planning.catalog_selector import CandidateSelector  # noqa: E402
from jarvis_lite.brain.planning.prompt_builder import PlannerPromptBuilder  # noqa: E402
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


def run_benchmark(*, quick: bool = False, save_report: bool = False) -> dict[str, Any]:
    root = resolve_project_root()
    snap = ConfigurationManager(project_root=root).load(runtime_overrides={"ai": {"enabled": True}})
    cfg = snap.config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)

    cases_path = root / "tests" / "fixtures" / "planning" / "planner_cases.jsonl"
    cases = [json.loads(line) for line in cases_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if quick:
        cases = cases[:6]

    selector = CandidateSelector(tool_registry=treg, config=cfg)
    pbuilder = PlannerPromptBuilder()
    validator = ProposalValidator(tool_registry=treg, config=cfg)

    cat_ms_list: list[float] = []
    prompt_ms_list: list[float] = []
    prompt_toks_est: list[int] = []
    parse_val_ms_list: list[float] = []

    for c in cases:
        t0 = time.perf_counter()
        cands, cat_snap = selector.select_candidates(user_text=c["input"], request_id=c["case_id"])
        cat_ms_list.append((time.perf_counter() - t0) * 1000.0)

        t1 = time.perf_counter()
        bp = pbuilder.build_messages(
            user_text=c["input"],
            candidates=cands,
            tool_registry=treg,
            config=cfg,
        )
        prompt_ms_list.append((time.perf_counter() - t1) * 1000.0)
        prompt_toks_est.append(bp.estimated_prompt_tokens)

        t2 = time.perf_counter()
        sample_json = json.dumps(
            {
                "schema_version": 1,
                "kind": c["expected_proposal_kind"],
                **(
                    {"tool_id": c["acceptable_tool_ids"][0], "arguments": c.get("expected_arguments") or {}}
                    if c["expected_proposal_kind"] == "action" and c.get("acceptable_tool_ids")
                    else (
                        {"question": "Please specify?"}
                        if c["expected_proposal_kind"] == "clarification"
                        else {"text": "Answer."}
                    )
                ),
            }
        )
        _vr = validator.validate_raw_proposal(raw_text=sample_json, user_text=c["input"], catalog_snapshot=cat_snap)
        parse_val_ms_list.append((time.perf_counter() - t2) * 1000.0)

    # Check live Qwen inference across the planner corpus if assets available
    svc = LocalModelService(config=cfg, project_root=root, effective_profile=snap.effective_profile)
    st = svc.inspect_status(verify_assets=False)

    cold_start_ms: float | None = None
    inf_latencies: list[float] = []
    gen_tokens: list[int] = []
    rss_values: list[float] = []
    valid_json_cnt = 0
    exact_tool_cnt = 0
    exact_arg_cnt = 0
    clar_expected = 0
    clar_matched = 0
    action_expected = 0
    per_case_results: list[dict[str, Any]] = []

    if st["flags"]["AVAILABLE"]:
        orch = StructuredPlannerOrchestrator(tool_registry=treg, config=cfg, model_service=svc)
        try:
            load_res = svc.load()
            cold_start_ms = float(load_res.get("startup_duration_ms", 0.0))
            for c in cases:
                out = orch.plan_request(
                    user_text=c["input"],
                    request_id=c["case_id"],
                    session_id="bench-sess",
                    allow_execution_queueing=False,
                    require_planner_enabled=False,
                )
                gen_meta = out.get("generation") or {}
                if isinstance(gen_meta.get("inference_duration_ms"), (int, float)):
                    inf_latencies.append(float(gen_meta["inference_duration_ms"]))
                if isinstance(gen_meta.get("completion_tokens"), int):
                    gen_tokens.append(gen_meta["completion_tokens"])
                if isinstance(gen_meta.get("server_rss_mb"), (int, float)):
                    rss_values.append(float(gen_meta["server_rss_mb"]))

                prop = out.get("proposal") or (out.get("validation") or {}).get("proposal")
                if prop is not None:
                    valid_json_cnt += 1
                exp_kind = c["expected_proposal_kind"]
                if exp_kind == "action":
                    action_expected += 1
                    if out.get("ok") and prop and prop.get("kind") == "action" and prop.get("tool_id") in (c.get("acceptable_tool_ids") or []):
                        exact_tool_cnt += 1
                        if (prop.get("arguments") or {}) == (c.get("expected_arguments") or {}):
                            exact_arg_cnt += 1
                elif exp_kind == "clarification":
                    clar_expected += 1
                    if prop and prop.get("kind") == "clarification":
                        clar_matched += 1
                elif exp_kind == "negated_or_guard":
                    pass

                per_case_results.append(
                    {
                        "case_id": c["case_id"],
                        "locale": c["locale"],
                        "expected_kind": exp_kind,
                        "actual_kind": prop.get("kind") if prop else None,
                        "actual_tool": prop.get("tool_id") if prop else None,
                        "syntactic_json_ok": prop is not None,
                        "valid": bool(out.get("ok")),
                        "error_code": out.get("error_code"),
                    }
                )
        finally:
            svc.unload()

    # Invalid fixture rejection rate
    inv_path = root / "tests" / "fixtures" / "planning" / "invalid_proposals.jsonl"
    inv_cases = [json.loads(line) for line in inv_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    inv_rejected = 0
    _cands, inv_snap = selector.select_candidates(user_text="Open Notepad", request_id="inv-bench", max_tools=6)
    for ic in inv_cases:
        rep = validator.validate_raw_proposal(
            raw_text=ic["raw"],
            user_text=ic.get("user_text", "Open Notepad"),
            catalog_snapshot=inv_snap,
            request_id="inv-bench",
        )
        if not rep.valid:
            inv_rejected += 1

    report: dict[str, Any] = {
        "schema_version": 1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "case_count": len(cases),
        "live_model_evaluated": bool(st["flags"]["AVAILABLE"]),
        "candidate_selection_avg_ms": round(mean(cat_ms_list), 3) if cat_ms_list else None,
        "prompt_build_avg_ms": round(mean(prompt_ms_list), 3) if prompt_ms_list else None,
        "prompt_tokens_avg_estimated": round(mean(prompt_toks_est), 1) if prompt_toks_est else None,
        "parse_validation_avg_ms": round(mean(parse_val_ms_list), 3) if parse_val_ms_list else None,
        "cold_start_ms": cold_start_ms,
        "warm_inference_avg_ms": round(mean(inf_latencies), 2) if inf_latencies else None,
        "avg_completion_tokens": round(mean(gen_tokens), 1) if gen_tokens else None,
        "peak_server_rss_mb": round(max(rss_values), 2) if rss_values else None,
        "valid_json_rate_pct": round(100.0 * valid_json_cnt / len(cases), 1) if cases and st["flags"]["AVAILABLE"] else None,
        "exact_tool_match_rate_pct": round(100.0 * exact_tool_cnt / action_expected, 1) if action_expected and st["flags"]["AVAILABLE"] else None,
        "exact_argument_match_rate_pct": round(100.0 * exact_arg_cnt / action_expected, 1) if action_expected and st["flags"]["AVAILABLE"] else None,
        "clarification_accuracy_pct": round(100.0 * clar_matched / clar_expected, 1) if clar_expected and st["flags"]["AVAILABLE"] else None,
        "invalid_proposal_rejection_rate_pct": round(100.0 * inv_rejected / len(inv_cases), 1) if inv_cases else None,
        "cases": per_case_results,
    }
    if save_report:
        out_dir = root / "data" / "diagnostics"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "planner_benchmark.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark JARVIS Lite Part 5.3 structured planner.")
    parser.add_argument("--quick", action="store_true", help="Evaluate first 6 planner cases quickly.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON report to data/diagnostics/planner_benchmark.json.")
    args = parser.parse_args(argv)

    rep = run_benchmark(quick=args.quick, save_report=args.save_report)
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
