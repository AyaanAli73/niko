"""Measured offline Whisper Tiny / whisper.cpp latency, RSS, and RTF benchmark harness."""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import struct
import time
import wave
from pathlib import Path
from typing import Any, Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat
from jarvis_lite.voice.stt import (
    FakeSpeechRecognitionProvider,
    SpeechRecognitionService,
)


def _synth_pcm(seconds: float = 2.0) -> bytes:
    n = int(round(seconds * 16000))
    return struct.pack(
        f"<{n}h",
        *(int(2500 * math.sin(2.0 * math.pi * 440.0 * i / 16000.0)) for i in range(n)),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark offline Part 6.3 STT latency, peak RSS, and temp cleanup.")
    parser.add_argument("--quick", action="store_true", help="Run compact benchmark pass.")
    parser.add_argument("--real-model", action="store_true", help="Run benchmark on genuine whisper-cli.exe + ggml-tiny.bin.")
    parser.add_argument("--wav", default=None, help="Optional real WAV sample to benchmark instead of synthetic tone.")
    parser.add_argument("--threads", type=int, default=2, help="CPU thread count (1..8).")
    parser.add_argument("--language", default="auto", help="Language code: auto | en | hi.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON benchmark report to docs/reports/stt_benchmark_latest.json.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    snap = mgr.load()
    cfg = snap.config
    root = mgr.get_paths().project_root
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)

    stt_cfg = dataclasses.replace(
        cfg.voice.stt,
        enabled=True,
        threads=max(1, min(8, args.threads)),
        privacy=dataclasses.replace(cfg.voice.stt.privacy, allow_temporary_wav=True),
    )
    eff_cfg = dataclasses.replace(cfg, voice=dataclasses.replace(cfg.voice, stt=stt_cfg))

    provider = None
    mode = "real_model" if args.real_model else "synthetic_fake"
    if not args.real_model:
        provider = FakeSpeechRecognitionProvider(
            config=eff_cfg,
            raw_text="open notepad benchmark sample",
            detected_language="en" if args.language == "auto" else args.language,
        )

    svc = SpeechRecognitionService(
        config=eff_cfg,
        project_root=root,
        budget_manager=budget,
        provider=provider,
    )

    samples: list[tuple[str, bytes, AudioFormat]] = []
    if args.wav:
        with wave.open(str(Path(args.wav).resolve()), "rb") as w:
            fmt = AudioFormat(sample_rate=w.getframerate(), channels=w.getnchannels(), sample_width_bytes=w.getsampwidth())
            samples.append((Path(args.wav).name, w.readframes(w.getnframes()), fmt))
    else:
        durations = (1.5, 3.0) if args.quick else (1.5, 3.0, 5.0)
        for sec in durations:
            samples.append((f"synthetic_{sec:.1f}s", _synth_pcm(sec), TARGET_CAPTURE_FORMAT))

    runs: list[dict[str, Any]] = []
    try:
        for label, pcm, fmt in samples:
            t0 = time.monotonic()
            res = svc.transcribe_pcm(pcm_bytes=pcm, audio_format=fmt, language=args.language)
            wall_ms = (time.monotonic() - t0) * 1000.0
            runs.append(
                {
                    "sample": label,
                    "audio_duration_ms": res.audio_duration_ms,
                    "wall_ms": round(wall_ms, 2),
                    "transcription_duration_ms": round(res.transcription_duration_ms, 2),
                    "inference_ms": res.recognition_metrics.inference_ms,
                    "cleanup_ms": res.recognition_metrics.cleanup_ms,
                    "peak_worker_rss_mb": res.recognition_metrics.peak_worker_rss_mb,
                    "realtime_factor": res.realtime_factor,
                    "status": res.status.value,
                    "detected_language": res.detected_language,
                    "cleanup_status": res.cleanup_status,
                    "error_code": res.error_code,
                    "raw_text_redacted_length": len(res.raw_text),
                }
            )
    finally:
        svc.shutdown()

    tmp_root = root / "data" / "voice" / "tmp"
    residual = [str(p.relative_to(root)) for p in tmp_root.rglob("*")] if tmp_root.exists() else []
    report = {
        "benchmark": "part_6_3_stt",
        "mode": mode,
        "threads": stt_cfg.threads,
        "language": args.language,
        "runs": runs,
        "residual_temp_files": residual,
    }
    if args.save_report:
        rep_path = root / "docs" / "reports" / "stt_benchmark_latest.json"
        rep_path.parent.mkdir(parents=True, exist_ok=True)
        rep_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for r in runs:
            print(
                f"[{mode}] {r['sample']}: wall={r['wall_ms']}ms rtf={r['realtime_factor']} "
                f"rss={r['peak_worker_rss_mb']}MB status={r['status']} cleanup={r['cleanup_status']}"
            )
        print(f"Residual temp files: {len(residual)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
