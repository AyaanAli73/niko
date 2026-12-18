"""Latency and RSS benchmark for Part 6.4 normalization, tokenization, numbers, and rules-first voice routing."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from pathlib import Path
from typing import Sequence

import psutil

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.normalization.literal_spans import extract_protected_literal_spans
from jarvis_lite.voice.normalization.number_parser import VoiceNumericParser
from jarvis_lite.voice.normalization.tokenizer import tokenize_transcript
from jarvis_lite.voice.voice_router import VoiceCommandBridge


def _pct95(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, int(round(0.95 * (len(s) - 1))))
    return round(s[idx], 4)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Part 6.4 warm normalization & rules-first routing latencies.")
    parser.add_argument("--iterations", type=int, default=100)
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = Path(".").resolve()
    t_app0 = time.perf_counter()
    app = JarvisApplication(project_root=root)
    snap = app.initialize()
    t_init0 = time.perf_counter()
    bridge = VoiceCommandBridge(command_service=app.command_service, config=snap.config)
    norm_init_ms = (time.perf_counter() - t_init0) * 1000.0
    _ = t_app0

    samples = (
        "Jarvis, browser khol do.",
        "वॉल्यूम चालीस कर दो।",
        "YouTube par Blender animation tutorial search karo.",
        "Chrome mat kholo.",
        "Notepad mein Hello World likho.",
    )
    tok_ms: list[float] = []
    num_ms: list[float] = []
    lit_ms: list[float] = []
    norm_ms: list[float] = []
    route_ms: list[float] = []

    num_p = VoiceNumericParser()
    try:
        for i in range(max(10, args.iterations)):
            s = samples[i % len(samples)]
            t0 = time.perf_counter()
            tokenize_transcript(s)
            tok_ms.append((time.perf_counter() - t0) * 1000.0)

            t1 = time.perf_counter()
            num_p.extract_command_number(s)
            num_ms.append((time.perf_counter() - t1) * 1000.0)

            t2 = time.perf_counter()
            extract_protected_literal_spans(s)
            lit_ms.append((time.perf_counter() - t2) * 1000.0)

            t3 = time.perf_counter()
            nres = bridge.normalizer.normalize(s)
            norm_ms.append((time.perf_counter() - t3) * 1000.0)

            t4 = time.perf_counter()
            bridge.process_raw_transcript_text(s)
            route_ms.append((time.perf_counter() - t4) * 1000.0)
            _ = nres

        rss_mb = round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 2)
        report = {
            "benchmark": "part_6_4_voice_pipeline",
            "iterations": max(10, args.iterations),
            "normalizer_init_ms": round(norm_init_ms, 3),
            "tokenization_median_ms": round(statistics.median(tok_ms), 4),
            "tokenization_p95_ms": _pct95(tok_ms),
            "number_parsing_median_ms": round(statistics.median(num_ms), 4),
            "literal_extraction_median_ms": round(statistics.median(lit_ms), 4),
            "total_normalization_median_ms": round(statistics.median(norm_ms), 4),
            "total_normalization_p95_ms": _pct95(norm_ms),
            "rules_first_voice_routing_median_ms": round(statistics.median(route_ms), 4),
            "rules_first_voice_routing_p95_ms": _pct95(route_ms),
            "process_rss_mb": rss_mb,
            "advisory_p95_under_20ms_met": _pct95(norm_ms) < 20.0,
        }
        if args.save_report:
            out_p = root / "docs" / "reports" / "voice_pipeline_benchmark_latest.json"
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(
                f"Norm median={report['total_normalization_median_ms']}ms p95={report['total_normalization_p95_ms']}ms | "
                f"Route median={report['rules_first_voice_routing_median_ms']}ms p95={report['rules_first_voice_routing_p95_ms']}ms | "
                f"RSS={rss_mb}MB"
            )
        return 0
    finally:
        app.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
