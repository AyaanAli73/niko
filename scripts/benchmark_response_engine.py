"""Benchmark Part 7.3 template initialization, rendering latency, verbosity, & RSS overhead."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time

import psutil

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.responses import ResponseContext, ResponseService
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus


def _pct95(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark ResponseService initialization and warm rendering.")
    parser.add_argument("--iterations", type=int, default=300)
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    proc = psutil.Process()
    rss_before = proc.memory_info().rss / (1024 * 1024)

    t0 = time.monotonic()
    svc = ResponseService(config=cfg, project_root=root)
    init_ms = (time.monotonic() - t0) * 1000.0

    fixtures = [
        ActionResult(request_id="b1", tool_id="apps.open", status=ActionResultStatus.OK, outcome=ActionOutcome.VERIFIED, safe_message="Chrome opened", observed_state={"alias": "Chrome", "display_name": "Chrome"}),
        ActionResult(request_id="b2", tool_id="workflows.run", status=ActionResultStatus.OK, outcome=ActionOutcome.PARTIALLY_EXECUTED, safe_message="3 of 5 done", observed_state={"completed_count": 3, "total_count": 5}),
        ActionResult(request_id="b3", tool_id="audio.set_volume", status=ActionResultStatus.FAILED, outcome=ActionOutcome.TIMEOUT, error_code="TIMEOUT", safe_message="Timed out"),
    ]
    lat: list[float] = []
    lengths: list[int] = []
    iters = max(20, int(args.iterations))
    for i in range(iters):
        ar = fixtures[i % len(fixtures)]
        ctx = ResponseContext(
            request_id=f"bench_{i}",
            preferred_language=("en", "hi", "hinglish")[i % 3],
            personality_id=("classic_jarvis", "friendly", "professional", "minimal")[i % 4],
            verbosity=("concise", "balanced", "detailed")[i % 3],
        )
        ts = time.monotonic()
        msg = svc.render_from_action_result(ar, context=ctx)
        lat.append((time.monotonic() - ts) * 1000.0)
        lengths.append(len(msg.speech_text))

    rss_after = proc.memory_info().rss / (1024 * 1024)
    report = {
        "benchmark": "phase_07_part_7_3_response_engine",
        "iterations": iters,
        "init_ms": round(init_ms, 2),
        "warm_render_median_ms": round(statistics.median(lat), 4),
        "warm_render_p95_ms": round(_pct95(lat), 4),
        "advisory_p95_target_ms": 10.0,
        "meets_p95_target": _pct95(lat) <= 10.0,
        "avg_speech_chars": round(sum(lengths) / len(lengths), 1),
        "rss_before_mb": round(rss_before, 2),
        "rss_after_mb": round(rss_after, 2),
        "rss_delta_mb": round(rss_after - rss_before, 2),
    }
    if args.save_report:
        out = root / "docs" / "reports" / "response_engine_benchmark_latest.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2) if args.json else f"Response render median={report['warm_render_median_ms']}ms p95={report['warm_render_p95_ms']}ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
