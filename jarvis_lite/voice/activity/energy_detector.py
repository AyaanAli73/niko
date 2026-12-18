"""Safe int16 frame-level energy, peak, ZCR, and clipping feature extraction (no NumPy)."""

from __future__ import annotations

import math
from array import array

from jarvis_lite.voice.activity.errors import VadError
from jarvis_lite.voice.activity.models import AudioFrame, FrameFeatures

VAD_DBFS_FLOOR = -120.0
INT16_SCALE = 32768.0


def _to_dbfs(amp: float) -> float:
    if amp <= 0.0 or not math.isfinite(amp):
        return VAD_DBFS_FLOOR
    val = 20.0 * math.log10(amp / INT16_SCALE)
    if not math.isfinite(val):
        return VAD_DBFS_FLOOR
    return max(VAD_DBFS_FLOOR, round(val, 2))


def compute_frame_features(
    frame: AudioFrame,
    *,
    clipping_threshold_ratio: float = 0.99,
    noise_floor_dbfs: float | None = None,
) -> FrameFeatures:
    """Compute bounded RMS, peak, ZCR, DC-offset, and margin over noise for one frame."""
    if len(frame.pcm_payload) % 2 != 0:
        raise VadError("VAD_FRAME_INVALID", f"Frame {frame.frame_index} has odd byte length {len(frame.pcm_payload)}.")

    samples = array("h")
    samples.frombytes(frame.pcm_payload)
    n = len(samples)
    if n == 0:
        return FrameFeatures(
            frame_index=frame.frame_index,
            rms_dbfs=VAD_DBFS_FLOOR,
            peak_dbfs=VAD_DBFS_FLOOR,
            clipping_count=0,
            zero_crossing_rate=0.0,
            dc_offset_ratio=0.0,
            noise_floor_dbfs=noise_floor_dbfs,
            activity_margin_db=None,
        )

    clip_limit = max(1, int(round(32767.0 * clipping_threshold_ratio)))
    sum_sq = 0
    sum_val = 0
    peak = 0
    clipping_count = 0
    crossings = 0

    prev = samples[0]
    for idx, s in enumerate(samples):
        sum_sq += s * s
        sum_val += s
        abs_s = -s if s < 0 else s
        if abs_s > peak:
            peak = abs_s
        if abs_s >= clip_limit:
            clipping_count += 1
        if idx > 0 and ((prev < 0 <= s) or (prev >= 0 > s)):
            crossings += 1
        prev = s

    rms = math.sqrt(sum_sq / float(n))
    rms_dbfs = _to_dbfs(rms)
    peak_dbfs = _to_dbfs(float(peak))
    zcr = round(crossings / float(max(1, n - 1)), 4)
    dc_offset = round(abs(sum_val / float(n)) / INT16_SCALE, 5)
    margin = round(rms_dbfs - noise_floor_dbfs, 2) if noise_floor_dbfs is not None else None

    return FrameFeatures(
        frame_index=frame.frame_index,
        rms_dbfs=rms_dbfs,
        peak_dbfs=peak_dbfs,
        clipping_count=clipping_count,
        zero_crossing_rate=zcr,
        dc_offset_ratio=dc_offset,
        noise_floor_dbfs=noise_floor_dbfs,
        activity_margin_db=margin,
    )
