"""Independent conservative audio quality assessment for segmented utterances."""

from __future__ import annotations

from jarvis_lite.config.schema import VoiceVadConfig
from jarvis_lite.voice.activity.endpoint_detector import EndpointSummary
from jarvis_lite.voice.activity.models import (
    AudioQualityAssessment,
    AudioQualityFlag,
    DetectorState,
    StopReason,
)


def assess_utterance_quality(
    *,
    config: VoiceVadConfig,
    summary: EndpointSummary,
    stop_reason: StopReason,
    overflowed: bool,
    device_changed: bool,
    cancelled: bool,
    activity_duration_ms: float,
) -> AudioQualityAssessment:
    """Assess signal usability cleanly without inventing speech confidence scores."""
    flags: list[AudioQualityFlag] = []

    if cancelled:
        flags.append(AudioQualityFlag.INCOMPLETE_CAPTURE)
        return AudioQualityAssessment(
            flags=tuple(flags),
            usable_for_transcription=False,
            review_required=False,
            materially_corrupted=True,
            estimated_snr_db=None,
            summary="Capture cancelled; excluded from transcription.",
        )

    if overflowed or stop_reason in {
        StopReason.INPUT_OVERFLOW,
        StopReason.DEVICE_DISCONNECTED,
        StopReason.CAPTURE_ERROR,
        StopReason.APPLICATION_SHUTDOWN,
    }:
        if overflowed or stop_reason == StopReason.INPUT_OVERFLOW:
            flags.append(AudioQualityFlag.INPUT_OVERFLOW)
        flags.append(AudioQualityFlag.INCOMPLETE_CAPTURE)

    if device_changed:
        flags.append(AudioQualityFlag.DEVICE_CHANGED)
    if summary.had_clipping:
        flags.append(AudioQualityFlag.CLIPPING_DETECTED)
    if summary.effective_thresholds.excessive_noise:
        flags.append(AudioQualityFlag.EXCESSIVE_BACKGROUND_NOISE)
    if not summary.noise_estimate.reliable:
        flags.append(AudioQualityFlag.NOISE_ESTIMATE_UNCERTAIN)

    if not summary.speech_detected:
        flags.append(AudioQualityFlag.NO_ACTIVITY_DETECTED)
        if summary.max_rms_dbfs <= -60.0:
            flags.append(AudioQualityFlag.LOW_SIGNAL_LEVEL)
        if summary.terminal_state == DetectorState.UNCERTAIN:
            flags.append(AudioQualityFlag.BOUNDARY_ESTIMATE_UNCERTAIN)
    else:
        if activity_duration_ms < float(config.minimum_activity_ms):
            flags.append(AudioQualityFlag.UTTERANCE_TOO_SHORT)
        if summary.max_rms_dbfs < -45.0:
            flags.append(AudioQualityFlag.LOW_SIGNAL_LEVEL)
        if stop_reason in {StopReason.MAX_DURATION_REACHED, StopReason.BUFFER_LIMIT_REACHED}:
            flags.append(AudioQualityFlag.UTTERANCE_POSSIBLY_TRUNCATED)
        if summary.boundary_uncertain and AudioQualityFlag.BOUNDARY_ESTIMATE_UNCERTAIN not in flags:
            flags.append(AudioQualityFlag.BOUNDARY_ESTIMATE_UNCERTAIN)

    est_snr: float | None = None
    if summary.noise_estimate.noise_floor_dbfs is not None and summary.speech_detected:
        # Explicit energy-vs-estimated-floor delta (NOT ground-truth clean SNR).
        est_snr = round(summary.max_rms_dbfs - summary.noise_estimate.noise_floor_dbfs, 2)

    materially_corrupted = bool(
        (overflowed or stop_reason in {StopReason.INPUT_OVERFLOW, StopReason.DEVICE_DISCONNECTED, StopReason.CAPTURE_ERROR})
        and config.reject_materially_corrupted_audio
    )
    truncated = AudioQualityFlag.UTTERANCE_POSSIBLY_TRUNCATED in flags
    excessive_noise = AudioQualityFlag.EXCESSIVE_BACKGROUND_NOISE in flags
    uncertain = summary.terminal_state == DetectorState.UNCERTAIN

    if materially_corrupted or summary.total_samples == 0:
        usable = False
        review_req = True
    elif summary.terminal_state == DetectorState.NO_ACTIVITY:
        usable = False
        review_req = False
    else:
        usable = True
        review_req = bool(
            truncated
            or excessive_noise
            or uncertain
            or summary.had_clipping
            or AudioQualityFlag.UTTERANCE_TOO_SHORT in flags
        )

    dedup_flags = tuple(dict.fromkeys(flags))
    flag_names = ", ".join(f.value for f in dedup_flags) if dedup_flags else "NONE"
    return AudioQualityAssessment(
        flags=dedup_flags,
        usable_for_transcription=usable,
        review_required=review_req,
        materially_corrupted=materially_corrupted,
        estimated_snr_db=est_snr,
        summary=f"usable={usable}, review_required={review_req}, flags=[{flag_names}]",
    )
