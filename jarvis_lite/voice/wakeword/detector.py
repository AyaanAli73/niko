"""Wake-word threshold, hysteresis, debounce, cooldown, and false-wake prevention detector."""

from __future__ import annotations

import time
from typing import Callable

from jarvis_lite.voice.wakeword.models import WakeFramePrediction


class WakeDebounceDetector:
    """Counts distinct debounced wake events with hysteresis re-arm and cooldown suppression."""

    def __init__(
        self,
        *,
        phrase_id: str = "hey_jarvis",
        threshold: float = 0.60,
        consecutive_detection_frames: int = 2,
        cooldown_seconds: float = 2.0,
        hysteresis_release_margin: float = 0.15,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._phrase_id = phrase_id
        self._threshold = max(0.10, min(0.99, float(threshold)))
        self._required_frames = max(1, int(consecutive_detection_frames))
        self._cooldown_s = max(0.2, float(cooldown_seconds))
        self._rearm_threshold = max(0.05, self._threshold - hysteresis_release_margin)
        self._clock = clock_fn

        self._frame_index = 0
        self._consecutive_hits = 0
        self._cooldown_until = 0.0
        self._needs_rearm = False

    def reset(self, *, enter_cooldown_seconds: float = 0.0) -> None:
        self._consecutive_hits = 0
        self._needs_rearm = False
        if enter_cooldown_seconds > 0.0:
            self._cooldown_until = max(self._cooldown_until, self._clock() + float(enter_cooldown_seconds))

    def observe_score(self, score: float, *, now_monotonic: float | None = None) -> WakeFramePrediction:
        now = float(now_monotonic) if now_monotonic is not None else float(self._clock())
        s = max(0.0, min(1.0, float(score)))
        self._frame_index += 1

        if self._needs_rearm:
            if s < self._rearm_threshold:
                self._needs_rearm = False
            else:
                return WakeFramePrediction(
                    wake_phrase_id=self._phrase_id,
                    observed_score=s,
                    frame_index=self._frame_index,
                    observed_at_monotonic=now,
                    detection_status="COOLDOWN_SUPPRESSED",
                    consecutive_hits=0,
                )

        if now < self._cooldown_until:
            self._consecutive_hits = 0
            return WakeFramePrediction(
                wake_phrase_id=self._phrase_id,
                observed_score=s,
                frame_index=self._frame_index,
                observed_at_monotonic=now,
                detection_status="COOLDOWN_SUPPRESSED",
                consecutive_hits=0,
            )

        if s >= self._threshold:
            self._consecutive_hits += 1
            if self._consecutive_hits >= self._required_frames:
                hits = self._consecutive_hits
                self._consecutive_hits = 0
                self._cooldown_until = now + self._cooldown_s
                self._needs_rearm = True
                return WakeFramePrediction(
                    wake_phrase_id=self._phrase_id,
                    observed_score=s,
                    frame_index=self._frame_index,
                    observed_at_monotonic=now,
                    detection_status="DETECTED",
                    consecutive_hits=hits,
                )
            return WakeFramePrediction(
                wake_phrase_id=self._phrase_id,
                observed_score=s,
                frame_index=self._frame_index,
                observed_at_monotonic=now,
                detection_status="POSSIBLE",
                consecutive_hits=self._consecutive_hits,
            )

        self._consecutive_hits = 0
        return WakeFramePrediction(
            wake_phrase_id=self._phrase_id,
            observed_score=s,
            frame_index=self._frame_index,
            observed_at_monotonic=now,
            detection_status="BELOW_THRESHOLD",
            consecutive_hits=0,
        )
