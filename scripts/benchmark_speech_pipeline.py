"""Measure Part 7.4 first-audio latency, sentence chunking, cache hits, prefetch, and RAM overhead."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from typing import Any

import psutil

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.playback.sentence_chunker import chunk_text_for_speech
from jarvis_lite.voice.tts import SpeechSynthesisService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Phase 07 Part 7.4 async speech pipeline.")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--real-provider", action="store_true")
    parser.add_argument("--compare-cache", action="store_true")
    parser.add_argument("--compare-prefetch", action="store_true")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    proc = psutil.Process(os.getpid())
    baseline_rss_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    multi_sentence = (
        "Good morning, sir. Opening Google Chrome now. "
        "Your workspace files are ready for review. Please confirm if you want me to proceed."
    )
    static_phrase = "Certainly, sir."

    t_chunk0 = time.perf_counter()
    chunks, _ = chunk_text_for_speech(multi_sentence)
    chunking_ms = round((time.perf_counter() - t_chunk0) * 1000.0, 4)

    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True}}}
    ).config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    svc = SpeechSynthesisService(config=cfg, project_root=root, budget_manager=budget)

    real_results: dict[str, Any] = {}
    try:
        if args.real_provider or not args.quick:
            # Cold & warm chunked speech (no speaker output)
            t0 = time.perf_counter()
            r_cold = svc.speak_async(multi_sentence, language="en-gb", play=False).result(timeout=30.0)
            cold_total_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            warm_first: list[float] = []
            warm_total: list[float] = []
            iters = 1 if args.quick else 2
            for _ in range(iters):
                r_w = svc.speak_async(multi_sentence, language="en-gb", play=False, allow_cache=False).result(timeout=30.0)
                warm_first.append(r_w.first_audio_ms or 0.0)
                warm_total.append(r_w.elapsed_ms)

            real_results["chunked_en"] = {
                "status": r_cold.status.value,
                "provider_id": r_cold.actual_provider,
                "chunks": r_cold.total_chunks,
                "cold_first_audio_ms": round(r_cold.first_audio_ms or 0.0, 2),
                "cold_total_ms": cold_total_ms,
                "warm_first_audio_median_ms": round(statistics.median(warm_first), 2),
                "warm_total_median_ms": round(statistics.median(warm_total), 2),
            }

        if args.compare_cache:
            r_miss = svc.speak_async(static_phrase, language="en-gb", play=False).result(timeout=20.0)
            r_hit = svc.speak_async(static_phrase, language="en-gb", play=False).result(timeout=20.0)
            real_results["cache_comparison"] = {
                "miss_ms": round(r_miss.elapsed_ms, 2),
                "hit_ms": round(r_hit.elapsed_ms, 2),
                "cache_stats": svc.cache.stats().to_dict(),
            }

        if args.compare_prefetch:
            cfg_no_pre = ConfigurationManager(project_root=root).load(
                runtime_overrides={"voice": {"tts": {"enabled": True, "queue": {"prefetch_chunks": 0}}}}
            ).config
            svc_np = SpeechSynthesisService(config=cfg_no_pre, project_root=root, budget_manager=budget)
            try:
                r_np = svc_np.speak_async(multi_sentence, language="en-gb", play=False, allow_cache=False).result(timeout=30.0)
                r_pf = svc.speak_async(multi_sentence, language="en-gb", play=False, allow_cache=False).result(timeout=30.0)
                real_results["prefetch_comparison"] = {
                    "no_prefetch_total_ms": round(r_np.elapsed_ms, 2),
                    "prefetch_1_total_ms": round(r_pf.elapsed_ms, 2),
                }
            finally:
                svc_np.shutdown()

        # Cancellation responsiveness benchmark
        t_stop0 = time.perf_counter()
        svc.stop_speaking(reason="benchmark_idle_stop")
        stop_latency_ms = round((time.perf_counter() - t_stop0) * 1000.0, 3)
    finally:
        svc.shutdown()

    after_rss_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    report = {
        "benchmark": "part_7_4_speech_pipeline",
        "chunking_ms": chunking_ms,
        "chunk_count_sample": len(chunks),
        "idle_stop_latency_ms": stop_latency_ms,
        "baseline_rss_mb": baseline_rss_mb,
        "after_rss_mb": after_rss_mb,
        "delta_rss_mb": round(after_rss_mb - baseline_rss_mb, 2),
        "results": real_results,
    }

    if args.save_report:
        out_path = root / "docs" / "reports" / "speech_pipeline_benchmark_latest.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("JARVIS Lite — Speech Pipeline Benchmark (Part 7.4)")
        print(f"Chunking       : {chunking_ms} ms ({len(chunks)} chunks) | Stop latency: {stop_latency_ms} ms")
        print(f"Memory         : baseline={baseline_rss_mb} MB | after={after_rss_mb} MB (delta={report['delta_rss_mb']} MB)")
        if real_results:
            print(f"Results        : {real_results}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
