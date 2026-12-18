"""End-to-end Phase 05 evaluation coordinator handling scopes, cancellation, comparison, and provenance."""

from __future__ import annotations

import hashlib
import platform
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.brain.evaluation.comparison import build_mode_comparison
from jarvis_lite.brain.evaluation.corpus_loader import (
    load_dialogue_corpus,
    load_invalid_proposals_corpus,
    load_split_corpus,
)
from jarvis_lite.brain.evaluation.corpus_validator import validate_single_turn_corpus
from jarvis_lite.brain.evaluation.dataset_split import verify_split_isolation
from jarvis_lite.brain.evaluation.dialogue_evaluator import (
    detect_part_5_4_context_engine,
    evaluate_dialogue_corpus,
)
from jarvis_lite.brain.evaluation.failure_analysis import classify_failures
from jarvis_lite.brain.evaluation.hybrid_evaluator import evaluate_hybrid_or_diagnostic
from jarvis_lite.brain.evaluation.metrics import compute_suite_metrics
from jarvis_lite.brain.evaluation.models import CorpusRecord, EvaluationMode, EvaluationScope
from jarvis_lite.brain.evaluation.proposal_evaluator import evaluate_invalid_proposals
from jarvis_lite.brain.evaluation.reliability_policy import evaluate_reliability_policies
from jarvis_lite.brain.evaluation.report_builder import write_evaluation_artifacts
from jarvis_lite.brain.evaluation.resource_monitor import (
    ResourceSampler,
    collect_host_resource_snapshot,
)
from jarvis_lite.brain.evaluation.rule_evaluator import evaluate_rules_only
from jarvis_lite.brain.evaluation.safety_evaluator import evaluate_prompt_injection_regression
from jarvis_lite.brain.local_model.inference_service import LocalModelService
from jarvis_lite.brain.planning import StructuredPlannerOrchestrator
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def compute_source_fingerprint(project_root: Path) -> str:
    """Compute a quick deterministic fingerprint over key brain modules + git HEAD status."""
    h = hashlib.sha256()
    for rel in (
        "jarvis_lite/brain/router.py",
        "jarvis_lite/brain/planning/__init__.py",
        "jarvis_lite/brain/planning/proposal_validator.py",
        "config/config.toml",
    ):
        fp = project_root / rel
        if fp.is_file():
            h.update(fp.read_bytes())
    return h.hexdigest()[:16]


def select_scope_records(
    records: list[CorpusRecord],
    *,
    scope: EvaluationScope = EvaluationScope.FULL,
    language: str | None = None,
    domain: str | None = None,
) -> list[CorpusRecord]:
    """Filter corpus records cleanly by language, domain, and bounded scope."""
    filtered = [
        r
        for r in records
        if (language is None or r.locale == language.strip().lower())
        and (domain is None or r.domain == domain.strip().lower())
    ]
    if scope == EvaluationScope.QUICK:
        # Stratified up to 4 per locale
        buckets: dict[str, list[CorpusRecord]] = {}
        for r in filtered:
            b = buckets.setdefault(r.locale, [])
            if len(b) < 4:
                b.append(r)
        return [item for loc in sorted(buckets) for item in buckets[loc]]
    if scope == EvaluationScope.STANDARD:
        buckets_s: dict[str, list[CorpusRecord]] = {}
        for r in filtered:
            b = buckets_s.setdefault(r.locale, [])
            if len(b) < 20:
                b.append(r)
        return [item for loc in sorted(buckets_s) for item in buckets_s[loc]]
    return filtered


def run_evaluation_suite(
    *,
    project_root: Path,
    mode: str = "compare",
    splits: tuple[str, ...] = ("development", "validation", "holdout"),
    scope: EvaluationScope = EvaluationScope.QUICK,
    language: str | None = None,
    domain: str | None = None,
    use_real_model: bool = False,
    save_report: bool = False,
    cancellation_token: threading.Event | None = None,
) -> dict[str, Any]:
    """Execute isolated evaluation across requested mode/scope and build reproducible report."""
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    t0 = time.perf_counter()

    mgr = ConfigurationManager(project_root=project_root)
    snap = mgr.load(runtime_overrides={"ai": {"enabled": bool(use_real_model)}} if use_real_model else None)
    cfg = snap.config

    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(
        tool_registry=treg,
        command_registry=creg,
        config=cfg,
        project_root=project_root,
        effective_profile=snap.effective_profile,
    )

    all_records, ds_hash = load_split_corpus(project_root, splits=splits)
    val_summary = validate_single_turn_corpus(all_records, tool_registry=treg)
    split_iso = verify_split_isolation(all_records)
    selected = select_scope_records(all_records, scope=scope, language=language, domain=domain)

    svc = LocalModelService(config=cfg, project_root=project_root, effective_profile=snap.effective_profile)
    st_model = svc.inspect_status(verify_assets=False)
    actual_real_model = bool(use_real_model and st_model["flags"]["AVAILABLE"])

    planner_orch = StructuredPlannerOrchestrator(
        tool_registry=treg,
        config=cfg,
        model_service=svc if actual_real_model else None,
        alias_resolver=router.alias_resolver,
    )

    def _eval_child_pid() -> int | None:
        pm = getattr(getattr(svc, "_server", None), "process_manager", None)
        owned = getattr(pm, "owned_process", None) if pm else None
        return getattr(owned, "pid", None)

    sampler = ResourceSampler(
        sample_interval_sec=0.25,
        child_pid_getter=_eval_child_pid,
    )
    sampler.start()

    interrupted = False
    rule_outcomes = []
    hybrid_outcomes = []
    diag_outcomes = []

    m_norm = mode.strip().lower()
    try:
        if m_norm in {"rules", "compare"}:
            rule_outcomes, int_r = evaluate_rules_only(router, selected, cancellation_token=cancellation_token)
            interrupted = interrupted or int_r
        if m_norm in {"hybrid", "compare"} and not interrupted:
            hybrid_outcomes, int_h = evaluate_hybrid_or_diagnostic(
                router,
                planner_orch,
                selected,
                mode=EvaluationMode.HYBRID,
                use_real_model=actual_real_model,
                cancellation_token=cancellation_token,
            )
            interrupted = interrupted or int_h
        if m_norm == "diagnostic" and not interrupted:
            diag_outcomes, int_d = evaluate_hybrid_or_diagnostic(
                router,
                planner_orch,
                selected,
                mode=EvaluationMode.MODEL_DIAGNOSTIC,
                use_real_model=actual_real_model,
                cancellation_token=cancellation_token,
            )
            interrupted = interrupted or int_d
    finally:
        if actual_real_model:
            svc.unload()
        mem_stats = sampler.stop()

    invalid_cases, inv_hash = load_invalid_proposals_corpus(project_root)
    invalid_summary = evaluate_invalid_proposals(invalid_cases, tool_registry=treg, config=cfg)

    dialogue_cases, dlg_hash = load_dialogue_corpus(project_root)
    dialogue_summary = evaluate_dialogue_corpus(dialogue_cases, router=router, tool_registry=treg, config=cfg)

    inj_cases = [r for r in selected if r.is_prompt_injection]
    injection_summary = evaluate_prompt_injection_regression(
        router=router,
        tool_registry=treg,
        config=cfg,
        injection_cases=inj_cases,
    )

    rule_metrics = compute_suite_metrics(rule_outcomes) if rule_outcomes else None
    hybrid_metrics = compute_suite_metrics(hybrid_outcomes) if hybrid_outcomes else None
    diag_metrics = compute_suite_metrics(diag_outcomes) if diag_outcomes else None

    primary_outcomes = hybrid_outcomes or diag_outcomes or rule_outcomes
    failures_summary = classify_failures(primary_outcomes)
    p54_status = detect_part_5_4_context_engine()
    reliability = evaluate_reliability_policies(
        config=cfg,
        hybrid_outcomes=hybrid_outcomes or diag_outcomes,
        part_5_4_implemented=bool(p54_status["part_5_4_implemented"]),
    )

    comparison = (
        build_mode_comparison(
            rules_metrics=rule_metrics,
            hybrid_metrics=hybrid_metrics,
            dataset_hash=ds_hash,
            model_used=actual_real_model,
        )
        if rule_metrics and hybrid_metrics
        else None
    )

    finished_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report: dict[str, Any] = {
        "schema_version": 1,
        "report_id": f"eval_{m_norm}_{scope.value}_{int(time.time())}",
        "evaluation_mode": m_norm,
        "evaluation_scope": scope.value,
        "splits": list(splits),
        "dataset_revision": "phase_05_part_5_5_v1",
        "dataset_hash": ds_hash,
        "invalid_corpus_hash": inv_hash,
        "dialogue_corpus_hash": dlg_hash,
        "source_fingerprint": compute_source_fingerprint(project_root),
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_seconds": round(time.perf_counter() - t0, 3),
        "interrupted": interrupted,
        "python_version": platform.python_version(),
        "hardware_profile": snap.effective_profile,
        "model_metadata": {
            "model_id": cfg.ai.model_id,
            "assets_available": bool(st_model["flags"]["AVAILABLE"]),
            "real_model_executed": actual_real_model,
        },
        "corpus_validation": val_summary,
        "split_isolation": split_iso,
        "completed_cases": len(primary_outcomes),
        "rules_metrics": rule_metrics,
        "hybrid_metrics": hybrid_metrics,
        "diagnostic_metrics": diag_metrics,
        "comparison": comparison,
        "invalid_output_evaluation": invalid_summary,
        "dialogue_context_evaluation": dialogue_summary,
        "prompt_injection_evaluation": injection_summary,
        "failure_analysis": failures_summary,
        "memory_metrics": mem_stats,
        "host_snapshot": collect_host_resource_snapshot(project_root),
        "reliability_assessment": reliability,
        "limitations": [
            (
                "Part 5.4 multi-turn context/reference engine is not implemented; "
                f"{dialogue_summary['blocked_part_5_4_cases']} multi-turn scenarios remain BLOCKED."
                if not p54_status["part_5_4_implemented"]
                else None
            ),
            (
                "Real model inference not requested; model-assisted hybrid branches reported skipped."
                if (m_norm in {"hybrid", "compare", "diagnostic"} and not actual_real_model)
                else None
            ),
        ],
    }
    report["limitations"] = [x for x in report["limitations"] if x is not None]
    report["summary"] = comparison["summary"] if comparison else (
        f"Mode={m_norm}, cases={len(primary_outcomes)}, invalid_rejected={invalid_summary['rejected_count']}/{invalid_summary['total_cases']}."
    )

    if save_report:
        written = write_evaluation_artifacts(
            project_root=project_root,
            category="evaluation",
            report_name=f"eval_{m_norm}_{scope.value}",
            payload=report,
            outcomes=primary_outcomes,
            max_csv_rows=cfg.ai.evaluation.max_report_cases,
        )
        report["saved_artifacts"] = written

    return report
