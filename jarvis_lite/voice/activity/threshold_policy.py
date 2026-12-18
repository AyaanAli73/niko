"""Validated hysteresis onset/offset threshold calculation for VAD."""

from __future__ import annotations

import math

from jarvis_lite.config.schema import VoiceVadConfig
from jarvis_lite.voice.activity.errors import VadError
from jarvis_lite.voice.activity.models import EffectiveThresholds, NoiseEstimate

EXCESSIVE_NOISE_FLOOR_DBFS = -28.0
MAX_ONSET_THRESHOLD_DBFS = -12.0
MIN_HYSTERESIS_GAP_DB = 2.0


def resolve_effective_thresholds(
    config: VoiceVadConfig,
    noise: NoiseEstimate | None,
) -> EffectiveThresholds:
    """Compute effective onset/offset thresholds with strict hysteresis ordering."""
    fixed_on = float(config.fixed_onset_dbfs)
    fixed_off = float(config.fixed_offset_dbfs)
    on_margin = float(config.adaptive_onset_margin_db)
    off_margin = float(config.adaptive_offset_margin_db)

    for v in (fixed_on, fixed_off, on_margin, off_margin):
        if not math.isfinite(v):
            raise VadError("VAD_THRESHOLD_INVALID", "VAD thresholds must be finite numbers.")
    if fixed_on - fixed_off < MIN_HYSTERESIS_GAP_DB or on_margin <= off_margin:
        raise VadError("VAD_THRESHOLD_INVALID", "Onset threshold/margin must exceed offset with hysteresis gap.")

    if not config.adaptive_noise_enabled or noise is None or noise.noise_floor_dbfs is None:
        return EffectiveThresholds(
            onset_dbfs=round(fixed_on, 2),
            offset_dbfs=round(fixed_off, 2),
            adaptive_applied=False,
            noise_floor_dbfs=noise.noise_floor_dbfs if noise else None,
            excessive_noise=False,
            uncertain=bool(noise is None or not noise.reliable),
            reason="fixed_fallback_defaults",
        )

    nf = float(noise.noise_floor_dbfs)
    raw_onset = max(fixed_on, nf + on_margin)
    raw_offset = max(fixed_off, nf + off_margin)

    # Guard against contradictory thresholds if ambient noise approaches full scale
    excessive = nf > EXCESSIVE_NOISE_FLOOR_DBFS or raw_onset > MAX_ONSET_THRESHOLD_DBFS
    onset = min(MAX_ONSET_THRESHOLD_DBFS, raw_onset)
    offset = min(onset - MIN_HYSTERESIS_GAP_DB, raw_offset)
    if onset - offset < MIN_HYSTERESIS_GAP_DB:
        offset = onset - MIN_HYSTERESIS_GAP_DB

    return EffectiveThresholds(
        onset_dbfs=round(onset, 2),
        offset_dbfs=round(offset, 2),
        adaptive_applied=True,
        noise_floor_dbfs=round(nf, 2),
        excessive_noise=excessive,
        uncertain=(not noise.reliable) or excessive,
        reason="excessive_ambient_noise" if excessive else ("adaptive" if noise.reliable else "adaptive_early"),
    )
