"""Non-blocking live signal indicator state for push-to-talk meters."""

from __future__ import annotations

import time
from collections.abc import Callable

from jarvis_lite.voice.audio_buffer import BoundedAudioBuffer
from jarvis_lite.voice.models import (
    AudioFormat,
    CaptureLifecycleState,
    RecordingIndicatorSnapshot,
)
from jarvis_lite.voice.signal_metrics import DBFS_FLOOR, compute_signal_metrics


def build_indicator_snapshot(
    *,
    active: bool,
    state: CaptureLifecycleState,
    started_at_monotonic: float | None,
    buffer: BoundedAudioBuffer | None,
    native_format: AudioFormat | None,
    device_name: str,
    silence_dbfs_threshold: float = -55.0,
    clipping_threshold_ratio: float = 0.99,
    vad_state: str = "IDLE",
    noise_floor_dbfs: float | None = None,
    clock_fn: Callable[[], float] = time.monotonic,
) -> RecordingIndicatorSnapshot:
    """Compute a fast, non-blocking level meter snapshot from recent tail PCM bytes."""
    elapsed = 0.0
    if started_at_monotonic is not None and active:
        elapsed = max(0.0, clock_fn() - started_at_monotonic)

    if buffer is None or native_format is None:
        return RecordingIndicatorSnapshot(
            active=active,
            state=state,
            elapsed_seconds=elapsed,
            rms_dbfs=DBFS_FLOOR,
            peak_dbfs=DBFS_FLOOR,
            is_clipping=False,
            overflowed=False,
            dropped_frames=0,
            device_name=device_name,
            vad_state=vad_state,
            noise_floor_dbfs=noise_floor_dbfs,
        )

    tail_bytes_needed = native_format.expected_bytes(0.1)  # latest 100 ms window
    recent = buffer.peek_recent_bytes(max(1024, tail_bytes_needed))
    _, dropped_frames, overflowed, _ = buffer.snapshot_stats()

    if not recent:
        return RecordingIndicatorSnapshot(
            active=active,
            state=state,
            elapsed_seconds=elapsed,
            rms_dbfs=DBFS_FLOOR,
            peak_dbfs=DBFS_FLOOR,
            is_clipping=False,
            overflowed=overflowed,
            dropped_frames=dropped_frames,
            device_name=device_name,
            vad_state=vad_state,
            noise_floor_dbfs=noise_floor_dbfs,
        )

    metrics = compute_signal_metrics(
        recent,
        native_format,
        silence_dbfs_threshold=silence_dbfs_threshold,
        clipping_threshold_ratio=clipping_threshold_ratio,
    )
    return RecordingIndicatorSnapshot(
        active=active,
        state=state,
        elapsed_seconds=elapsed,
        rms_dbfs=metrics.rms_dbfs,
        peak_dbfs=metrics.peak_dbfs,
        is_clipping=metrics.is_clipped,
        overflowed=overflowed,
        dropped_frames=dropped_frames,
        device_name=device_name,
        vad_state=vad_state,
        noise_floor_dbfs=noise_floor_dbfs,
    )
