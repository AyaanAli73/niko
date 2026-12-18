"""Idle CPU, RAM, wake-frame latency, and resource cleanup benchmarks (no mic auto-activation)."""

from __future__ import annotations

import os
import statistics
import time
from typing import Any

import psutil

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.wakeword.activation_controller import WakeActivationController
from jarvis_lite.voice.wakeword.openwakeword_backend import probe_openwakeword_dependencies
from jarvis_lite.voice.wakeword.provider import (
    WAKE_FRAME_BYTES,
    BaseWakeWordProvider,
    FakeWakeWordProvider,
)


def _sample_process_metrics(proc: psutil.Process, logical_cpus: int) -> dict[str, Any]:
    mem = proc.memory_info()
    vm = psutil.virtual_memory()
    raw_cpu = proc.cpu_percent(interval=0.05)
    return {
        "rss_mb": round(mem.rss / (1024 * 1024), 2),
        "available_system_ram_mb": round(vm.available / (1024 * 1024), 2),
        "single_core_cpu_pct": round(raw_cpu, 2),
        "total_machine_cpu_pct": round(raw_cpu / max(1, logical_cpus), 2),
    }


def run_idle_voice_benchmark(
    *,
    config: JarvisConfig,
    budget_manager: ResourceBudgetManager,
    wake_provider: BaseWakeWordProvider | None = None,
    frames: int = 50,
) -> dict[str, Any]:
    """Compare idle/mic-closed, PTT-ready, wake-armed, wake-suspended, and post-disable states."""
    proc = psutil.Process(os.getpid())
    logical_cpus = psutil.cpu_count(logical=True) or 1
    proc.cpu_percent(interval=None)  # prime CPU delta counter

    idle_metrics = _sample_process_metrics(proc, logical_cpus)
    ptt_ready_metrics = _sample_process_metrics(proc, logical_cpus)

    oww_installed, oww_compat, oww_note = probe_openwakeword_dependencies()
    used_provider_kind = "real" if wake_provider is not None else "synthetic_controller_overhead"
    provider = wake_provider or FakeWakeWordProvider(default_score=0.02)

    ctrl = WakeActivationController(
        config=config,
        budget_manager=budget_manager,
        provider=provider,
    )
    ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)

    silent_frame = b"\x00" * WAKE_FRAME_BYTES
    frame_latencies_ms: list[float] = []
    for i in range(max(5, int(frames))):
        t0 = time.perf_counter()
        ctrl.feed_audio_chunk(silent_frame, now_monotonic=100.0 + i * 0.08)
        frame_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    wake_armed_metrics = _sample_process_metrics(proc, logical_cpus)
    ctrl.suspend_wake_listening(reason="assistant_playback")
    wake_suspended_metrics = _sample_process_metrics(proc, logical_cpus)
    ctrl.disable_wake_listening()
    wake_disabled_metrics = _sample_process_metrics(proc, logical_cpus)

    p95_frame_ms = (
        sorted(frame_latencies_ms)[min(len(frame_latencies_ms) - 1, int(0.95 * len(frame_latencies_ms)))]
        if frame_latencies_ms
        else 0.0
    )
    return {
        "cpu_normalization_note": f"total_machine_cpu_pct = single_core_cpu_pct / {logical_cpus} logical cores",
        "logical_cpus": logical_cpus,
        "wake_provider_measured": used_provider_kind,
        "openwakeword_installed": oww_installed,
        "openwakeword_compatible": oww_compat,
        "openwakeword_note": oww_note,
        "states": {
            "idle_mic_closed": idle_metrics,
            "push_to_talk_ready": ptt_ready_metrics,
            "wake_armed": wake_armed_metrics,
            "wake_suspended": wake_suspended_metrics,
            "wake_disabled_cleanup": wake_disabled_metrics,
        },
        "wake_frame_latency_median_ms": round(statistics.median(frame_latencies_ms), 4),
        "wake_frame_latency_p95_ms": round(p95_frame_ms, 4),
        "keeps_up_with_80ms_frames": p95_frame_ms < 80.0,
        "mic_closed_after_disable": not ctrl.mic_stream_active,
        "buffer_capacity_seconds": config.voice.capture.buffer_capacity_seconds,
        "wake_pre_roll_ms": config.voice.wakeword.pre_roll_ms,
    }
