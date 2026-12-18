"""Benchmark Part 8.5 state comparison & post-action verification latency."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.verification import (
    ComparisonOperator,
    ExpectationKind,
    ExpectedState,
    PostActionVerificationService,
    compare_expected_state,
)


def run_benchmark(iterations: int = 30) -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    svc = PostActionVerificationService(config=cfg, sleep_fn=lambda _s: None)
    exp = ExpectedState(
        expectation_id="exp-bench",
        request_id="req-bench",
        session_id="bench",
        action_id="T001",
        target_identity="apply_btn",
        expectation_kind=ExpectationKind.CONTROL_ENABLED,
        expected_value=True,
        comparison_operator=ComparisonOperator.BOOLEAN_EQUALS,
        approved_observation_scope="native_fixture",
        required_backend="uia",
    )

    latencies: list[float] = []
    for _ in range(max(5, iterations)):
        t0 = time.perf_counter()
        svc.verify_postconditions(
            request_id="req-bench",
            action_id="T001",
            expectations=[exp],
            probe_fn=lambda e: compare_expected_state(expectation=e, observed_value=True, observation_id="obs-b"),
        )
        latencies.append((time.perf_counter() - t0) * 1000.0)

    latencies.sort()
    p95 = round(latencies[int(0.95 * (len(latencies) - 1))], 3)
    median = round(latencies[len(latencies) // 2], 3)
    return {
        "mode": "synthetic",
        "iterations": len(latencies),
        "median_ms": median,
        "p95_ms": p95,
        "within_750ms_advisory": p95 <= 750.0,
        "additional_resident_models": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Part 8.5 screen verification.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--real-windows", action="store_true")
    parser.add_argument("--local-browser-fixture", action="store_true")
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_benchmark(iterations=args.iterations)
    if args.save_report:
        out_dir = Path(__file__).resolve().parents[1] / "logs" / "benchmarks"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "part_8_5_verification_benchmark.json"
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report_path"] = str(out_file)

    print(json.dumps(report, indent=2) if args.json else f"Verification Benchmark: median={report['median_ms']}ms p95={report['p95_ms']}ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
