"""Benchmark Part 8.4 target normalization, filtering, ranking & ambiguity assessment."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.models import PhysicalBounds, PrivacyClassification
from jarvis_lite.vision.targeting.ambiguity_resolver import AmbiguityClarificationStore
from jarvis_lite.vision.targeting.candidate_ranker import filter_and_rank_candidates
from jarvis_lite.vision.targeting.models import TargetCandidate
from jarvis_lite.vision.targeting.multilingual_aliases import parse_target_request


def run_benchmark() -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    req = parse_target_request("Save button par click karo", session_id="bench")
    candidates = [
        TargetCandidate(
            candidate_id=f"cand-{i}",
            source_backend="uia",
            source_observation_id="obs-b",
            element_reference=f"E{i:03d}",
            session_id="bench",
            safe_name="Save" if i == 0 else f"Control {i}",
            control_role="BUTTON",
            automation_id=f"btn_{i}",
            observed_bounds=PhysicalBounds(left=10 + i * 5, top=10, right=60 + i * 5, bottom=40),
            enabled_state=True,
            visibility_state=True,
            privacy_classification=PrivacyClassification.PUBLIC_CHROME,
        )
        for i in range(50)
    ]

    latencies: list[float] = []
    for _ in range(30):
        t0 = time.perf_counter()
        elig, _rej = filter_and_rank_candidates(request=req, candidates=candidates, config=cfg)
        AmbiguityClarificationStore().assess_and_store(request=req, eligible_candidates=elig)
        latencies.append((time.perf_counter() - t0) * 1000.0)

    latencies.sort()
    p95 = round(latencies[int(0.95 * (len(latencies) - 1))], 3)
    median = round(latencies[len(latencies) // 2], 3)
    return {
        "candidate_count": 50,
        "iterations": 30,
        "median_ms": median,
        "p95_ms": p95,
        "within_20ms_advisory": p95 <= 20.0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Part 8.4 target selection.")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_benchmark()
    if args.save_report:
        out_dir = Path(__file__).resolve().parents[1] / "logs" / "benchmarks"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "part_8_4_target_selection_benchmark.json"
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report_path"] = str(out_file)

    print(json.dumps(report, indent=2) if args.json else f"Target Benchmark: median={report['median_ms']}ms p95={report['p95_ms']}ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
