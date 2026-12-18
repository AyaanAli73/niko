"""Latency, accuracy, and memory benchmark for the Phase 05 Part 5.1 fast rule router."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

from jarvis_lite.brain.models import RoutingDecisionStatus
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _load_corpus(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if s:
                records.append(json.loads(s))
    return records


def evaluate_corpus(router: BrainRouter, records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    status_ok = 0
    intent_total = 0
    intent_ok = 0
    tool_total = 0
    tool_ok = 0
    args_total = 0
    args_ok = 0
    clar_total = 0
    clar_ok = 0
    neg_total = 0
    neg_false_proposals = 0
    mismatches: list[dict[str, Any]] = []

    for rec in records:
        dec = router.route(rec["input"])
        exp_status = rec["expected_status"]
        exp_intent = rec.get("expected_intent")
        exp_tool = rec.get("expected_tool_id")
        exp_args = rec.get("expected_arguments")

        ok = dec.status.value == exp_status
        if ok:
            status_ok += 1

        if exp_intent is not None:
            intent_total += 1
            if dec.intent_id == exp_intent:
                intent_ok += 1
            else:
                ok = False

        if exp_tool is not None:
            tool_total += 1
            got_tool = dec.tool_proposal.tool_id if dec.tool_proposal else None
            if got_tool == exp_tool:
                tool_ok += 1
            else:
                ok = False

        if exp_args is not None:
            args_total += 1
            got_args = dec.tool_proposal.arguments if dec.tool_proposal else {}
            if all(got_args.get(k) == v for k, v in exp_args.items()):
                args_ok += 1
            else:
                ok = False

        if exp_status == RoutingDecisionStatus.CLARIFICATION_REQUIRED.value:
            clar_total += 1
            if dec.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED and dec.clarification is not None:
                clar_ok += 1

        if exp_status == RoutingDecisionStatus.NEGATED.value:
            neg_total += 1
            if dec.tool_proposal is not None or dec.status != RoutingDecisionStatus.NEGATED:
                neg_false_proposals += 1

        if not ok and len(mismatches) < 20:
            mismatches.append(
                {
                    "case_id": rec["case_id"],
                    "input": rec["input"],
                    "expected": rec,
                    "got_status": dec.status.value,
                    "got_intent": dec.intent_id,
                    "got_tool": dec.tool_proposal.tool_id if dec.tool_proposal else None,
                    "got_args": dec.tool_proposal.arguments if dec.tool_proposal else None,
                    "got_error": dec.error_code,
                }
            )

    return {
        "total_cases": total,
        "status_accuracy_pct": round((status_ok / total) * 100.0, 2) if total else 0.0,
        "intent_accuracy_pct": round((intent_ok / intent_total) * 100.0, 2) if intent_total else 0.0,
        "tool_accuracy_pct": round((tool_ok / tool_total) * 100.0, 2) if tool_total else 0.0,
        "argument_accuracy_pct": round((args_ok / args_total) * 100.0, 2) if args_total else 0.0,
        "clarification_accuracy_pct": round((clar_ok / clar_total) * 100.0, 2) if clar_total else 0.0,
        "negation_total": neg_total,
        "negation_false_proposal_count": neg_false_proposals,
        "mismatches": mismatches,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.benchmark_router",
        description="Benchmark Phase 05 Part 5.1 deterministic router latency, memory, and corpus accuracy.",
    )
    parser.add_argument("--quick", action="store_true", help="Run shorter 250-iteration latency loop.")
    parser.add_argument("--iterations", type=int, default=1000, help="Warm routing iterations.")
    parser.add_argument("--corpus", type=str, default=None, help="Optional path to JSONL corpus.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON benchmark report.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON report under data/reports/.")
    args = parser.parse_args(argv)

    iters = 250 if args.quick else max(1, args.iterations)
    root = resolve_project_root()
    corpus_path = Path(args.corpus) if args.corpus else (root / "tests" / "fixtures" / "commands" / "corpus.jsonl")

    proc = psutil.Process(os.getpid())
    rss_before_mb = proc.memory_info().rss / (1024 * 1024)

    t_init_0 = time.perf_counter()
    cfg = ConfigurationManager(project_root=root).load().config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg)
    cold_init_ms = round((time.perf_counter() - t_init_0) * 1000.0, 3)

    rss_after_mb = proc.memory_info().rss / (1024 * 1024)

    sample_commands = (
        "Open Chrome",
        "browser khol do",
        "Volume chalis kar do",
        'YouTube par "Learn Python with Ayaan" search karo',
        "Downloads mein PDF dhundo",
        "Open that thing",
        "Chrome mat kholo",
        'Desktop par "Python Projects" folder banao',
        'Type "Shutdown computer" in Notepad',
        "Coding workspace ready karo",
    )

    latencies_ms: list[float] = []
    # Warm-up 10 calls
    for cmd in sample_commands:
        router.route(cmd)

    wall_0 = time.perf_counter()
    for i in range(iters):
        utterance = sample_commands[i % len(sample_commands)]
        t0 = time.perf_counter()
        router.route(utterance)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
    wall_s = max(time.perf_counter() - wall_0, 1e-6)

    sorted_lats = sorted(latencies_ms)
    p95_idx = min(len(sorted_lats) - 1, int(0.95 * len(sorted_lats)))

    records = _load_corpus(corpus_path) if corpus_path.is_file() else []
    curated = [r for r in records if r.get("split", "curated") == "curated"]
    heldout = [r for r in records if r.get("split") == "heldout"]

    report: dict[str, Any] = {
        "schema_version": 1,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "hardware": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "rss_before_mib": round(rss_before_mb, 2),
            "rss_after_mib": round(rss_after_mb, 2),
            "router_rss_overhead_mib": round(max(0.0, rss_after_mb - rss_before_mb), 2),
        },
        "router": {
            "rule_count": len(router.rule_registry.list_rules()),
            "intent_count": len(router.intent_catalog.list_intents()),
            "planner_available": router.planner_provider.is_available(),
        },
        "latency": {
            "cold_init_ms": cold_init_ms,
            "iterations": iters,
            "median_ms": round(statistics.median(sorted_lats), 4),
            "p95_ms": round(sorted_lats[p95_idx], 4),
            "max_ms": round(max(sorted_lats), 4),
            "commands_per_second": round(iters / wall_s, 1),
        },
        "corpus": {
            "path": str(corpus_path.relative_to(root)) if corpus_path.is_relative_to(root) else str(corpus_path),
            "overall": evaluate_corpus(router, records) if records else {},
            "curated": evaluate_corpus(router, curated) if curated else {},
            "heldout": evaluate_corpus(router, heldout) if heldout else {},
        },
    }

    if args.save_report:
        out_dir = root / "data" / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "phase05_part51_router_benchmark.json"
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        lat = report["latency"]
        ov = report["corpus"]["overall"]
        print(
            f"Router Benchmark ({iters} iters): cold_init={lat['cold_init_ms']}ms "
            f"median={lat['median_ms']}ms p95={lat['p95_ms']}ms cps={lat['commands_per_second']}"
        )
        if ov:
            print(
                f"Corpus ({ov['total_cases']} cases): status={ov['status_accuracy_pct']}% "
                f"intent={ov['intent_accuracy_pct']}% args={ov['argument_accuracy_pct']}% "
                f"neg_unsafe={ov['negation_false_proposal_count']}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
