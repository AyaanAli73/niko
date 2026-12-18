"""Adaptive background noise-floor estimator using bounded quiet-frame statistics."""

from __future__ import annotations

import math
from collections import deque

from jarvis_lite.voice.activity.models import NoiseEstimate

MIN_VALID_NOISE_DBFS = -95.0
MAX_VALID_NOISE_DBFS = -18.0
MIN_RELIABLE_FRAMES = 5


class AdaptiveNoiseEstimator:
    """Estimates ambient background energy from quiet frames while freezing during speech."""

    def __init__(
        self,
        *,
        history_frames: int = 100,
        smoothing_alpha: float = 0.25,
        device_id: str = "",
    ) -> None:
        self._history: deque[float] = deque(maxlen=max(10, history_frames))
        self._alpha = max(0.05, min(0.8, smoothing_alpha))
        self._device_id = device_id
        self._smoothed_dbfs: float | None = None
        self._invalid_reason: str | None = None

    @property
    def device_id(self) -> str:
        return self._device_id

    def invalidate(self, reason: str, *, device_id: str = "") -> None:
        """Discard stale calibration when microphone or audio format changes."""
        self._history.clear()
        self._smoothed_dbfs = None
        self._device_id = device_id
        self._invalid_reason = reason

    def ensure_device(self, device_id: str) -> bool:
        """Reset calibration cleanly if device identity changed; return True if invalidated."""
        if self._device_id and device_id and self._device_id != device_id:
            self.invalidate("device_changed", device_id=device_id)
            return True
        if not self._device_id and device_id:
            self._device_id = device_id
        return False

    def observe_quiet_frame(
        self,
        rms_dbfs: float,
        *,
        clipping_count: int = 0,
        allow_update: bool = True,
    ) -> NoiseEstimate:
        """Update bounded noise-floor estimate only on eligible non-clipped quiet frames."""
        if not allow_update:
            return self.current_estimate()
        if not math.isfinite(rms_dbfs) or clipping_count > 0:
            return self.current_estimate()
        # Reject absurd outlier values beyond plausible PCM floor bounds
        if rms_dbfs > MAX_VALID_NOISE_DBFS:
            return self.current_estimate()

        clamped = max(MIN_VALID_NOISE_DBFS, min(MAX_VALID_NOISE_DBFS, float(rms_dbfs)))
        self._history.append(clamped)
        self._invalid_reason = None

        ordered = sorted(self._history)
        # 35th percentile reduces sensitivity to faint residual transients
        p_idx = min(len(ordered) - 1, max(0, int(0.35 * (len(ordered) - 1))))
        robust_sample = ordered[p_idx]

        if self._smoothed_dbfs is None:
            self._smoothed_dbfs = robust_sample
        else:
            self._smoothed_dbfs = (1.0 - self._alpha) * self._smoothed_dbfs + self._alpha * robust_sample

        return self.current_estimate()

    def current_estimate(self) -> NoiseEstimate:
        """Return current non-blocking statistical noise floor snapshot."""
        count = len(self._history)
        reliable = count >= MIN_RELIABLE_FRAMES and self._smoothed_dbfs is not None
        uncertain_reason: str | None = self._invalid_reason
        if not reliable and uncertain_reason is None:
            uncertain_reason = "insufficient_quiet_frames" if count > 0 else "no_quiet_frames_observed"
        return NoiseEstimate(
            noise_floor_dbfs=round(self._smoothed_dbfs, 2) if self._smoothed_dbfs is not None else None,
            sample_frame_count=count,
            reliable=reliable,
            device_id=self._device_id,
            uncertain_reason=uncertain_reason,
        )
