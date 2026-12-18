"""Router & CPU-profile performance, latency, and psutil RAM benchmark script."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.evaluation.corpus_loader import load_split_corpus  # noqa: E402
from jarvis_lite.brain.evaluation.latency_benchmark import (  # noqa: E402
    PROFILE_MATRIX,
    benchmark_deterministic_router,
    benchmark_model_profile,
)
from jarvis_lite.brain.evaluation.report_builder import write_evaluation_artifacts  # noqa: E402
from jarvis_lite.brain.evaluation.resource_monitor import collect_host_resource_snapshot  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark deterministic router & local CPU AI profiles.")
    parser.add_argument("--profile", choices=list(PROFILE_MATRIX) + ["compare"], default="balanced")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--iterations", type=int, default=3)
    parser.add_argument("--real-model", action="store_true", help="Run genuine Qwen2.5-0.5B inference under selected profile(s).")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    recs, ds_hash = load_split_corpus(root)
    iters = 1 if args.quick else max(1, min(10, args.iterations))

    router_bench = benchmark_deterministic_router(project_root=root, records=recs, iterations=iters)
    profiles_to_run = list(PROFILE_MATRIX) if args.profile == "compare" else [args.profile]
    model_profiles = [
        benchmark_model_profile(
            project_root=root,
            profile_name=p,
            iterations=1 if args.quick else min(3, iters),
            use_real_model=bool(args.real_model),
        )
        for p in profiles_to_run
    ]

    report: dict[str, Any] = {
        "schema_version": 1,
        "dataset_hash": ds_hash,
        "quick": bool(args.quick),
        "iterations": iters,
        "host_snapshot": collect_host_resource_snapshot(root),
        "deterministic_router_benchmark": router_bench,
        "model_profile_benchmarks": model_profiles,
        "summary": f"Router warm median={router_bench['median_ms']}ms p95={router_bench['p95_ms']}ms; profiles={profiles_to_run}.",
    }

    if args.save_report:
        report["saved_artifacts"] = write_evaluation_artifacts(
            project_root=root,
            category="benchmark",
            report_name="phase_05_intelligence_benchmark",
            payload=report,
        )

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(report["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
