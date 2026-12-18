"""Wake-word false-rejection and false-accepts-per-hour evaluator."""

from __future__ import annotations

from typing import Any

from jarvis_lite.voice.wakeword.detector import WakeDebounceDetector
from jarvis_lite.voice.wakeword.provider import WAKE_FRAME_BYTES, BaseWakeWordProvider


def evaluate_wakeword_sequences(
    *,
    provider: BaseWakeWordProvider,
    positive_clips: list[bytes],
    negative_clips: list[bytes],
    threshold: float = 0.60,
    consecutive_detection_frames: int = 2,
    cooldown_seconds: float = 2.0,
) -> dict[str, Any]:
    """Evaluate distinct debounced wake events on separated positive & negative PCM clips."""
    det = WakeDebounceDetector(
        threshold=threshold,
        consecutive_detection_frames=consecutive_detection_frames,
        cooldown_seconds=cooldown_seconds,
    )
    now_t = 100.0
    step_s = 0.08  # 80 ms frame step

    pos_hits = 0
    for clip in positive_clips:
        det.reset()
        triggered = False
        for off in range(0, len(clip) - (len(clip) % WAKE_FRAME_BYTES), WAKE_FRAME_BYTES):
            score = provider.process_audio_frame(clip[off : off + WAKE_FRAME_BYTES])
            pred = det.observe_score(score, now_monotonic=now_t)
            now_t += step_s
            if pred.detection_status == "DETECTED":
                triggered = True
        if triggered:
            pos_hits += 1
        now_t += cooldown_seconds + 0.2

    neg_events = 0
    neg_total_bytes = 0
    det.reset()
    for clip in negative_clips:
        usable = len(clip) - (len(clip) % WAKE_FRAME_BYTES)
        neg_total_bytes += usable
        for off in range(0, usable, WAKE_FRAME_BYTES):
            score = provider.process_audio_frame(clip[off : off + WAKE_FRAME_BYTES])
            pred = det.observe_score(score, now_monotonic=now_t)
            now_t += step_s
            if pred.detection_status == "DETECTED":
                neg_events += 1

    neg_hours = neg_total_bytes / (32000.0 * 3600.0)
    total_pos = len(positive_clips)
    missed = max(0, total_pos - pos_hits)
    frr = round(missed / float(total_pos), 4) if total_pos > 0 else None
    fah = round(neg_events / neg_hours, 4) if neg_hours > 0.0 else None

    return {
        "positive_attempts": total_pos,
        "positive_detected": pos_hits,
        "false_rejections": missed,
        "false_rejection_rate": frr,
        "negative_clips": len(negative_clips),
        "negative_audio_hours": round(neg_hours, 6),
        "distinct_false_wake_events": neg_events,
        "false_accepts_per_hour": fah,
        "threshold": threshold,
        "consecutive_detection_frames": consecutive_detection_frames,
        "cooldown_seconds": cooldown_seconds,
        "representative_hours_threshold_met": neg_hours >= 2.0 and total_pos >= 30,
    }
