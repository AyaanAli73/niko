"""Finite real-time PCM signal metrics (RMS, peak, dBFS, silence, clipping detection)."""

from __future__ import annotations

import math
from array import array

from jarvis_lite.voice.models import AudioFormat, AudioSignalMetrics

DBFS_FLOOR = -96.0
INT16_FULL_SCALE = 32768.0


def _amplitude_to_dbfs(amp: float) -> float:
    if amp <= 0.0 or not math.isfinite(amp):
        return DBFS_FLOOR
    ratio = amp / INT16_FULL_SCALE
    if ratio <= 0.0:
        return DBFS_FLOOR
    val = 20.0 * math.log10(ratio)
    if not math.isfinite(val):
        return DBFS_FLOOR
    return max(DBFS_FLOOR, round(val, 2))


def compute_signal_metrics(
    pcm_bytes: bytes,
    audio_format: AudioFormat,
    *,
    silence_dbfs_threshold: float = -55.0,
    clipping_threshold_ratio: float = 0.99,
) -> AudioSignalMetrics:
    """Compute bounded, NaN-free PCM amplitude and signal-quality metrics."""
    bpf = max(1, audio_format.bytes_per_frame)
    usable_len = (len(pcm_bytes) // bpf) * bpf
    if usable_len == 0:
        return AudioSignalMetrics(
            sample_rate=audio_format.sample_rate,
            channels=audio_format.channels,
            sample_width_bytes=audio_format.sample_width_bytes,
            total_frames=0,
            byte_length=len(pcm_bytes),
            duration_seconds=0.0,
            rms_amplitude=0.0,
            peak_amplitude=0.0,
            rms_dbfs=DBFS_FLOOR,
            peak_dbfs=DBFS_FLOOR,
            clipping_count=0,
            clipping_ratio=0.0,
            is_silence=True,
            is_clipped=False,
        )

    samples = array("h")
    samples.frombytes(pcm_bytes[:usable_len])
    total_samples = len(samples)
    total_frames = usable_len // bpf
    duration = total_frames / float(audio_format.sample_rate)

    clip_level = max(1, int(round(32767.0 * clipping_threshold_ratio)))
    sum_sq = 0
    peak = 0
    clipping_count = 0

    for sample in samples:
        abs_val = -sample if sample < 0 else sample
        sum_sq += sample * sample
        if abs_val > peak:
            peak = abs_val
        if abs_val >= clip_level:
            clipping_count += 1

    rms = math.sqrt(sum_sq / float(total_samples))
    rms_dbfs = _amplitude_to_dbfs(rms)
    peak_dbfs = _amplitude_to_dbfs(float(peak))
    clipping_ratio = round(clipping_count / float(total_samples), 6)

    is_silence = rms_dbfs <= silence_dbfs_threshold
    # Consider clipped if peak hits clip threshold on at least multiple samples or > 0.1% of samples
    is_clipped = clipping_count >= 3 and (clipping_ratio >= 0.0005 or peak >= 32767)

    return AudioSignalMetrics(
        sample_rate=audio_format.sample_rate,
        channels=audio_format.channels,
        sample_width_bytes=audio_format.sample_width_bytes,
        total_frames=total_frames,
        byte_length=usable_len,
        duration_seconds=round(duration, 4),
        rms_amplitude=round(rms, 2),
        peak_amplitude=float(peak),
        rms_dbfs=rms_dbfs,
        peak_dbfs=peak_dbfs,
        clipping_count=clipping_count,
        clipping_ratio=clipping_ratio,
        is_silence=is_silence,
        is_clipped=is_clipped,
    )
