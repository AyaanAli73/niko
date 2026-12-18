"""Measure actual TTS storage, RAM, CPU %, latency, and real-time factor for Kokoro vs Windows SAPI."""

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
from jarvis_lite.voice.tts import SpeechSynthesisService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark actual Part 7.1 TTS providers cleanly.")
    parser.add_argument("--iterations", type=int, default=3, help="Runs per sample phrase.")
    parser.add_argument("--save-report", action="store_true", help="Write docs/reports/tts_benchmark_latest.json.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    proc = psutil.Process(os.getpid())
    logical_cpus = psutil.cpu_count(logical=True) or 1
    proc.cpu_percent(interval=None)
    baseline_rss_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    en_text = "Good morning, sir. Google Chrome is ready."
    hi_text = "नमस्ते सर। क्रोम खुल गया है।"

    cfg_kokoro = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True, "provider": "kokoro_onnx"}}}
    ).config
    budget = ResourceBudgetManager(cfg_kokoro.performance, target_dir=root)
    svc_k = SpeechSynthesisService(config=cfg_kokoro, project_root=root, budget_manager=budget)
    diag = svc_k.get_status()

    kokoro_en_result: dict[str, Any]
    if diag["providers"]["providers"][0]["state"] in {"AVAILABLE", "OPERATIONALLY_VERIFIED"}:
        t0 = time.monotonic()
        first = svc_k.speak_text(en_text, language="en-gb", play=False)
        cold_ms = (time.monotonic() - t0) * 1000.0
        warm_lat = []
        rtfs = []
        for _ in range(max(1, int(args.iterations))):
            r = svc_k.speak_text(en_text, language="en-gb", play=False)
            warm_lat.append(r.synthesis_duration_ms)
            if r.audio_duration_ms > 0:
                rtfs.append(r.synthesis_duration_ms / r.audio_duration_ms)
        kokoro_en_result = {
            "status": first.status.value,
            "cold_ms": round(cold_ms, 2),
            "warm_median_ms": round(statistics.median(warm_lat), 2),
            "audio_duration_ms": round(first.audio_duration_ms, 2),
            "mean_rtf": round(statistics.mean(rtfs), 4) if rtfs else None,
        }
    else:
        kokoro_en_result = {
            "status": diag["providers"]["providers"][0]["state"],
            "note": "Kokoro ONNX deps/assets not installed yet; genuine neural benchmark pending asset approval.",
        }
    svc_k.shutdown()

    # Genuine offline Windows SAPI benchmark (SpMemoryStream — no speaker output)
    cfg_sapi = ConfigurationManager(project_root=root).load(
        runtime_overrides={"voice": {"tts": {"enabled": True, "provider": "windows_sapi"}}}
    ).config
    svc_s = SpeechSynthesisService(config=cfg_sapi, project_root=root, budget_manager=budget)
    sapi_lat: list[float] = []
    sapi_rtfs: list[float] = []
    last_sapi = None
    for _ in range(max(1, int(args.iterations))):
        r = svc_s.speak_text(en_text, language="en-us", play=False)
        last_sapi = r
        if r.status.value == "SYNTHESIZED":
            sapi_lat.append(r.synthesis_duration_ms)
            if r.audio_duration_ms > 0:
                sapi_rtfs.append(r.synthesis_duration_ms / r.audio_duration_ms)
    sapi_hi_res = svc_s.speak_text(hi_text, language="hi-in", play=False)
    svc_s.shutdown()

    after_rss_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    raw_cpu = proc.cpu_percent(interval=0.05)

    # Check actual local model storage on disk
    kokoro_dir = (root / "models" / "tts" / "kokoro").resolve()
    disk_bytes = sum(
        p.stat().st_size for p in kokoro_dir.rglob("*") if p.is_file()
    ) if kokoro_dir.is_dir() else 0

    report = {
        "benchmark": "phase_07_part_7_1_tts",
        "iterations": int(args.iterations),
        "logical_cpus": logical_cpus,
        "baseline_rss_mb": baseline_rss_mb,
        "post_benchmark_rss_mb": after_rss_mb,
        "single_core_cpu_pct": round(raw_cpu, 2),
        "total_machine_cpu_pct": round(raw_cpu / max(1, logical_cpus), 2),
        "kokoro_disk_bytes": disk_bytes,
        "kokoro_cpu_en": kokoro_en_result,
        "windows_sapi_en": {
            "status": last_sapi.status.value if last_sapi else "FAILED",
            "voice_id": last_sapi.voice_id if last_sapi else "",
            "median_ms": round(statistics.median(sapi_lat), 2) if sapi_lat else None,
            "audio_duration_ms": round(last_sapi.audio_duration_ms, 2) if last_sapi else 0.0,
            "mean_rtf": round(statistics.mean(sapi_rtfs), 4) if sapi_rtfs else None,
        },
        "windows_sapi_hi_honest_check": {
            "status": sapi_hi_res.status.value,
            "error_code": sapi_hi_res.error_code,
            "message": sapi_hi_res.message,
        },
    }

    if args.save_report:
        out_p = (root / "docs" / "reports" / "tts_benchmark_latest.json").resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
