"""Performance and resource benchmark for Phase 06 Part 6.1 audio capture & resampling."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from array import array
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.core.resource_budget import MIB  # noqa: E402
from jarvis_lite.tools.contracts import TrustedInputSource  # noqa: E402
from jarvis_lite.voice.audio_buffer import BoundedAudioBuffer  # noqa: E402
from jarvis_lite.voice.capture import VoiceCaptureManager  # noqa: E402
from jarvis_lite.voice.devices import enumerate_input_devices  # noqa: E402
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat  # noqa: E402
from jarvis_lite.voice.resampler import normalize_pcm_to_target  # noqa: E402
from jarvis_lite.voice.signal_metrics import compute_signal_metrics  # noqa: E402
from jarvis_lite.voice.sounddevice_backend import SoundDeviceAudioBackend  # noqa: E402


def _make_stereo_tone(sample_rate: int, seconds: float, freq_hz: float = 440.0) -> bytes:
    n = int(round(sample_rate * seconds))
    arr = array("h", [0] * (n * 2))
    for i in range(n):
        val = int(round(12000.0 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate)))
        arr[2 * i] = val
        arr[2 * i + 1] = val
    return arr.tobytes()


def run_benchmark(*, real_device: bool, seconds: float, save_report: bool) -> dict[str, Any]:
    proc = psutil.Process(os.getpid())
    baseline_rss_mb = round(proc.memory_info().rss / MIB, 2)

    backend = SoundDeviceAudioBackend()
    t0 = time.perf_counter()
    avail = backend.is_available()
    devs = enumerate_input_devices(backend, include_excluded=True) if avail else []
    discovery_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    post_discovery_rss_mb = round(proc.memory_info().rss / MIB, 2)

    # Synthetic DSP conversion benchmarks (3s stereo @ 48 kHz and 44.1 kHz -> 16 kHz mono)
    pcm_48k_stereo = _make_stereo_tone(48000, seconds)
    t_conv48 = time.perf_counter()
    norm_48, _ = normalize_pcm_to_target(
        pcm_48k_stereo,
        AudioFormat(sample_rate=48000, channels=2),
        TARGET_CAPTURE_FORMAT,
    )
    conv_48_ms = round((time.perf_counter() - t_conv48) * 1000.0, 2)

    pcm_44k_stereo = _make_stereo_tone(44100, seconds)
    t_conv44 = time.perf_counter()
    norm_44, _ = normalize_pcm_to_target(
        pcm_44k_stereo,
        AudioFormat(sample_rate=44100, channels=2),
        TARGET_CAPTURE_FORMAT,
    )
    conv_44_ms = round((time.perf_counter() - t_conv44) * 1000.0, 2)

    t_met = time.perf_counter()
    _ = compute_signal_metrics(norm_48, TARGET_CAPTURE_FORMAT)
    metrics_ms = round((time.perf_counter() - t_met) * 1000.0, 2)

    buf = BoundedAudioBuffer(
        native_format=TARGET_CAPTURE_FORMAT,
        max_bytes=TARGET_CAPTURE_FORMAT.expected_bytes(seconds + 1.0),
    )
    t_buf = time.perf_counter()
    chunk_sz = TARGET_CAPTURE_FORMAT.expected_bytes(0.02)
    for idx in range(0, len(norm_48), chunk_sz):
        buf.write(norm_48[idx : idx + chunk_sz])
    _ = buf.seal()
    buf.discard()
    buffer_ms = round((time.perf_counter() - t_buf) * 1000.0, 2)

    real_capture: dict[str, Any] = {"executed": False}
    if real_device and avail:
        mgr_cfg = ConfigurationManager(project_root=PROJECT_ROOT)
        snap = mgr_cfg.load()
        eff_cfg = replace(
            snap.config,
            voice=replace(
                snap.config.voice, capture=replace(snap.config.voice.capture, enabled=True)
            ),
        )
        cap_mgr = VoiceCaptureManager(config=eff_cfg, project_root=PROJECT_ROOT)
        try:
            proc.cpu_percent(interval=None)
            rss_before = round(proc.memory_info().rss / MIB, 2)
            t_real = time.perf_counter()
            res = cap_mgr.capture_for_duration(
                seconds=seconds,
                trigger_mode="test_mic",
                export_wav=False,
                input_source=TrustedInputSource.CLI_ONESHOT,
            )
            elapsed_ms = round((time.perf_counter() - t_real) * 1000.0, 2)
            cpu_pct = round(float(proc.cpu_percent(interval=None)), 2)
            rss_after = round(proc.memory_info().rss / MIB, 2)
            real_capture = {
                "executed": True,
                "success": res.success,
                "device_label": res.device.disambiguated_label if res.device else None,
                "native_format": res.native_format.to_dict() if res.native_format else None,
                "captured_duration_seconds": res.duration_seconds,
                "wall_elapsed_ms": elapsed_ms,
                "process_cpu_percent": cpu_pct,
                "rss_before_mb": rss_before,
                "rss_after_mb": rss_after,
                "rss_delta_mb": round(rss_after - rss_before, 2),
                "rms_dbfs": res.metrics.rms_dbfs if res.metrics else None,
                "peak_dbfs": res.metrics.peak_dbfs if res.metrics else None,
                "overflowed": res.overflowed,
            }
        finally:
            cap_mgr.shutdown()

    peak_rss_mb = round(proc.memory_info().rss / MIB, 2)
    report = {
        "schema_version": "1.0",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "benchmark_seconds": seconds,
        "backend_available": avail,
        "total_enumerated_inputs": len(devs),
        "discovery_ms": discovery_ms,
        "dsp_benchmarks": {
            "normalize_48k_stereo_to_16k_mono_ms": conv_48_ms,
            "normalize_44k_stereo_to_16k_mono_ms": conv_44_ms,
            "signal_metrics_ms": metrics_ms,
            "bounded_buffer_write_seal_discard_ms": buffer_ms,
            "output_16k_bytes_48k": len(norm_48),
            "output_16k_bytes_44k": len(norm_44),
        },
        "memory": {
            "baseline_rss_mb": baseline_rss_mb,
            "post_discovery_rss_mb": post_discovery_rss_mb,
            "peak_rss_mb": peak_rss_mb,
        },
        "real_capture": real_capture,
    }

    if save_report:
        out_dir = PROJECT_ROOT / "data" / "benchmarks"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "voice_capture_benchmark.json"
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report_path"] = str(out_path)

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark Phase 06 Part 6.1 audio capture performance."
    )
    parser.add_argument(
        "--synthetic", action="store_true", help="Benchmark pure-Python DSP & discovery."
    )
    parser.add_argument(
        "--real-device",
        action="store_true",
        help="Also run bounded live microphone capture benchmark.",
    )
    parser.add_argument(
        "--seconds",
        type=float,
        default=3.0,
        help="Duration for DSP/live capture benchmark (default: 3.0).",
    )
    parser.add_argument(
        "--save-report", action="store_true", help="Write report JSON to data/benchmarks/."
    )
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    args = parser.parse_args(argv)

    rep = run_benchmark(
        real_device=bool(args.real_device),
        seconds=max(0.5, min(10.0, float(args.seconds))),
        save_report=bool(args.save_report),
    )
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print("=" * 68)
        print("  JARVIS LITE - VOICE CAPTURE BENCHMARK (PART 6.1)")
        print("=" * 68)
        print(
            f"Discovery Time     : {rep['discovery_ms']} ms (inputs={rep['total_enumerated_inputs']})"
        )
        dsp = rep["dsp_benchmarks"]
        print(f"48k Stereo -> 16k  : {dsp['normalize_48k_stereo_to_16k_mono_ms']} ms")
        print(f"44.1k Stereo -> 16k: {dsp['normalize_44k_stereo_to_16k_mono_ms']} ms")
        print(f"Signal Metrics     : {dsp['signal_metrics_ms']} ms")
        print(f"Buffer Lifecycle   : {dsp['bounded_buffer_write_seal_discard_ms']} ms")
        mem = rep["memory"]
        print(f"Memory RSS (MB)    : baseline={mem['baseline_rss_mb']}, peak={mem['peak_rss_mb']}")
        if rep["real_capture"].get("executed"):
            rc = rep["real_capture"]
            print(
                f"Live Mic ({rc['device_label']}): success={rc['success']}, "
                f"dur={rc['captured_duration_seconds']}s, rss_delta={rc['rss_delta_mb']} MB, "
                f"rms={rc['rms_dbfs']} dBFS"
            )
        if rep.get("report_path"):
            print(f"Report Saved       : {rep['report_path']}")
        print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
