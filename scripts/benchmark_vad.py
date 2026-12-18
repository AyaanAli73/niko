"""CPU, latency, memory, and boundary accuracy benchmark for Part 6.2 VAD."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.core.resource_budget import MIB  # noqa: E402
from jarvis_lite.voice.activity.endpoint_detector import EndpointDetector  # noqa: E402
from jarvis_lite.voice.activity.frame_splitter import FrameSplitter  # noqa: E402
from jarvis_lite.voice.vad import VoiceActivityService  # noqa: E402
from tests.fixtures.audio.fixture_builder import build_vad_scenario  # noqa: E402


def run_vad_benchmark(*, iterations: int = 100, quick: bool = False, save_report: bool = False) -> dict[str, Any]:
    proc = psutil.Process(os.getpid())
    baseline_rss_mb = round(proc.memory_info().rss / MIB, 2)

    cfg_mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = cfg_mgr.load()

    t_init0 = time.perf_counter()
    svc = VoiceActivityService(snap.config)
    init_ms = round((time.perf_counter() - t_init0) * 1000.0, 3)

    scen = build_vad_scenario("clean_utterance_with_preroll")
    splitter = FrameSplitter(frame_duration_ms=snap.config.voice.vad.frame_duration_ms)
    frames = splitter.feed(scen.pcm_bytes)
    n_frames = len(frames)

    # Measure per-frame processing latency cleanly over repeated iterations
    iters = max(5, min(500, 20 if quick else iterations))
    frame_latencies_ms: list[float] = []
    utterance_latencies_ms: list[float] = []
    proc.cpu_percent(interval=None)

    for _ in range(iters):
        det = EndpointDetector(snap.config.voice.vad)
        t_u0 = time.perf_counter()
        for fr in frames:
            tf0 = time.perf_counter()
            det.process_frame(fr)
            frame_latencies_ms.append((time.perf_counter() - tf0) * 1000.0)
        det.finalize_summary()
        utterance_latencies_ms.append((time.perf_counter() - t_u0) * 1000.0)
        det.clear_buffers()

    cpu_pct = round(float(proc.cpu_percent(interval=None)), 2)

    frame_sorted = sorted(frame_latencies_ms)
    frame_median_ms = round(statistics.median(frame_sorted), 4)
    p95_idx = min(len(frame_sorted) - 1, int(0.95 * (len(frame_sorted) - 1)))
    frame_p95_ms = round(frame_sorted[p95_idx], 4)

    utt_median_ms = round(statistics.median(utterance_latencies_ms), 3)
    audio_duration_ms = (len(scen.pcm_bytes) / 2.0 / 16000.0) * 1000.0
    rtf = round((utt_median_ms / audio_duration_ms), 6) if audio_duration_ms > 0 else 0.0

    # Synthetic suite accuracy & boundary preservation check
    suite_names = (
        "digital_silence",
        "low_constant_noise",
        "transient_click",
        "immediate_onset",
        "clean_utterance_with_preroll",
        "paused_speech",
        "quiet_then_loud",
        "excessive_noise",
        "clipped_activity",
    )
    false_actives = 0
    missed_actives = 0
    uncertain_count = 0
    boundary_details: list[dict[str, Any]] = []

    for name in suite_names:
        sc = build_vad_scenario(name)
        res = svc.analyze_pcm(sc.pcm_bytes)
        expect_act = sc.expected_speech_start_sample is not None
        got_act = res.speech_start_sample is not None
        if not expect_act and res.status.value == "COMPLETED":
            false_actives += 1
        if expect_act and not got_act and res.status.value == "NO_ACTIVITY":
            missed_actives += 1
        if res.status.value == "UNCERTAIN":
            uncertain_count += 1
        boundary_details.append(
            {
                "scenario": name,
                "status": res.status.value,
                "original_ms": round(res.original_duration_ms, 1),
                "retained_ms": round(res.retained_duration_ms, 1),
                "pre_roll_ms": round(res.pre_roll_retained_ms, 1),
                "post_roll_ms": round(res.post_roll_retained_ms, 1),
                "usable": res.usable_for_transcription,
            }
        )

    peak_rss_mb = round(proc.memory_info().rss / MIB, 2)
    ring_bytes = (16000 * snap.config.voice.vad.pre_roll_ms // 1000) * 2
    report = {
        "schema_version": "1.0",
        "part": "Phase 06 Part 6.2",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "iterations": iters,
        "frames_per_scenario": n_frames,
        "detector_init_ms": init_ms,
        "latency": {
            "frame_interval_budget_ms": snap.config.voice.vad.frame_duration_ms,
            "frame_median_ms": frame_median_ms,
            "frame_p95_ms": frame_p95_ms,
            "utterance_median_ms": utt_median_ms,
            "scenario_audio_ms": round(audio_duration_ms, 1),
            "real_time_factor": rtf,
        },
        "resources": {
            "baseline_rss_mb": baseline_rss_mb,
            "peak_rss_mb": peak_rss_mb,
            "rss_delta_mb": round(peak_rss_mb - baseline_rss_mb, 2),
            "process_cpu_percent": cpu_pct,
            "pre_roll_ring_buffer_bytes": ring_bytes,
            "idle_mic_worker": False,
        },
        "synthetic_evaluation": {
            "total_scenarios": len(suite_names),
            "false_active_detections": false_actives,
            "missed_active_regions": missed_actives,
            "uncertain_count": uncertain_count,
            "uncertain_pct": round((uncertain_count / len(suite_names)) * 100.0, 2),
            "scenarios": boundary_details,
        },
    }

    if save_report:
        out_dir = PROJECT_ROOT / "data" / "benchmarks"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "vad_benchmark.json"
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report_path"] = str(out_path)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Part 6.2 VAD latency, memory, and boundary metrics.")
    parser.add_argument("--synthetic", action="store_true", help="Run synthetic corpus benchmark.")
    parser.add_argument("--quick", action="store_true", help="Run shorter 20-iteration pass.")
    parser.add_argument("--iterations", type=int, default=100, help="Iterations per frame benchmark (default: 100).")
    parser.add_argument("--save-report", action="store_true", help="Write report JSON under data/benchmarks/.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    rep = run_vad_benchmark(
        iterations=args.iterations,
        quick=bool(args.quick),
        save_report=bool(args.save_report),
    )
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        lat = rep["latency"]
        res = rep["resources"]
        ev = rep["synthetic_evaluation"]
        print("=" * 68)
        print("  JARVIS LITE - VOICE ACTIVITY DETECTION BENCHMARK (PART 6.2)")
        print("=" * 68)
        print(f"Frame Median / P95 : {lat['frame_median_ms']} ms / {lat['frame_p95_ms']} ms (budget {lat['frame_interval_budget_ms']} ms)")
        print(f"Utterance / RTF    : {lat['utterance_median_ms']} ms / {lat['real_time_factor']} RTF")
        print(f"Memory RSS (MB)    : baseline={res['baseline_rss_mb']}, peak={res['peak_rss_mb']}, ring={res['pre_roll_ring_buffer_bytes']} bytes")
        print(f"Synthetic Corpus   : {ev['total_scenarios']} scenarios, false_actives={ev['false_active_detections']}, missed={ev['missed_active_regions']}")
        if rep.get("report_path"):
            print(f"Report Saved       : {rep['report_path']}")
        print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
