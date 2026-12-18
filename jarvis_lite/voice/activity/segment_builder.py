"""Continuous boundary-preserving utterance segment construction and validation."""

from __future__ import annotations

import uuid

from jarvis_lite.config.schema import VoiceVadConfig
from jarvis_lite.voice.activity.endpoint_detector import EndpointSummary
from jarvis_lite.voice.activity.errors import VadError
from jarvis_lite.voice.activity.models import (
    AudioQualityAssessment,
    DetectorState,
    StopReason,
    UtteranceResult,
)
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat


def build_utterance_segment(
    *,
    raw_canonical_pcm: bytes,
    capture_id: str,
    request_id: str,
    source_format: AudioFormat,
    config: VoiceVadConfig,
    summary: EndpointSummary,
    assessment: AudioQualityAssessment,
    stop_reason: StopReason,
) -> UtteranceResult:
    """Slice continuous PCM audio preserving pre-roll, internal pauses, and post-roll safely."""
    sample_rate = TARGET_CAPTURE_FORMAT.sample_rate
    bytes_per_sample = TARGET_CAPTURE_FORMAT.bytes_per_frame
    total_samples = len(raw_canonical_pcm) // bytes_per_sample
    if len(raw_canonical_pcm) % bytes_per_sample != 0 or total_samples != summary.total_samples:
        raise VadError(
            "VAD_SEGMENT_INVALID",
            f"PCM alignment mismatch: bytes={len(raw_canonical_pcm)}, expected_samples={summary.total_samples}.",
        )

    original_ms = (total_samples / float(sample_rate)) * 1000.0
    pre_samples_cfg = (sample_rate * int(config.pre_roll_ms)) // 1000
    post_samples_cfg = (sample_rate * int(config.post_roll_ms)) // 1000

    # Handle material corruption / cancellation / empty audio cleanly
    if assessment.materially_corrupted or total_samples == 0:
        return UtteranceResult(
            utterance_id=f"utt_{uuid.uuid4().hex[:12]}",
            capture_id=capture_id,
            request_id=request_id,
            status=DetectorState.FAILED if stop_reason != StopReason.USER_CANCELLED else DetectorState.CANCELLED,
            detector_backend=config.backend,
            source_format=source_format,
            output_format=TARGET_CAPTURE_FORMAT,
            source_frame_count=summary.total_frames,
            output_frame_count=0,
            original_duration_ms=original_ms,
            retained_duration_ms=0.0,
            activity_duration_ms=0.0,
            speech_start_sample=summary.speech_start_sample,
            speech_end_sample=summary.speech_end_sample,
            segment_start_sample=0,
            segment_end_sample=0,
            noise_floor_dbfs=summary.noise_estimate.noise_floor_dbfs,
            effective_onset_threshold_dbfs=summary.effective_thresholds.onset_dbfs,
            effective_offset_threshold_dbfs=summary.effective_thresholds.offset_dbfs,
            pre_roll_retained_ms=0.0,
            post_roll_retained_ms=0.0,
            stop_reason=stop_reason,
            quality_flags=assessment.flags,
            quality_assessment=assessment,
            complete=False,
            usable_for_transcription=False,
            review_required=assessment.review_required,
            error_code="VAD_CANCELLED" if stop_reason == StopReason.USER_CANCELLED else "VAD_PROCESSING_FAILED",
            message=assessment.summary,
            pcm_bytes=b"",
        )

    # Conservative handling when activity is uncertain or excessive ambient noise is present.
    retains_full_for_uncertainty = bool(
        summary.terminal_state == DetectorState.UNCERTAIN and config.retain_full_capture_on_uncertainty
    )
    if summary.terminal_state == DetectorState.NO_ACTIVITY and not assessment.usable_for_transcription:
        return UtteranceResult(
            utterance_id=f"utt_{uuid.uuid4().hex[:12]}",
            capture_id=capture_id,
            request_id=request_id,
            status=DetectorState.NO_ACTIVITY,
            detector_backend=config.backend,
            source_format=source_format,
            output_format=TARGET_CAPTURE_FORMAT,
            source_frame_count=summary.total_frames,
            output_frame_count=0,
            original_duration_ms=original_ms,
            retained_duration_ms=0.0,
            activity_duration_ms=0.0,
            speech_start_sample=None,
            speech_end_sample=None,
            segment_start_sample=0,
            segment_end_sample=0,
            noise_floor_dbfs=summary.noise_estimate.noise_floor_dbfs,
            effective_onset_threshold_dbfs=summary.effective_thresholds.onset_dbfs,
            effective_offset_threshold_dbfs=summary.effective_thresholds.offset_dbfs,
            pre_roll_retained_ms=0.0,
            post_roll_retained_ms=0.0,
            stop_reason=stop_reason,
            quality_flags=assessment.flags,
            quality_assessment=assessment,
            complete=True,
            usable_for_transcription=False,
            review_required=False,
            error_code="VAD_NO_ACTIVITY",
            message="No acoustic activity exceeded configured thresholds.",
            pcm_bytes=b"",
        )

    if retains_full_for_uncertainty or not summary.speech_detected:
        seg_start = 0
        seg_end = total_samples
        pre_ret_ms = 0.0
        post_ret_ms = 0.0
        act_dur_ms = (
            ((summary.speech_end_sample - summary.speech_start_sample) / float(sample_rate)) * 1000.0
            if (summary.speech_start_sample is not None and summary.speech_end_sample is not None)
            else 0.0
        )
        status = DetectorState.UNCERTAIN
    else:
        assert summary.speech_start_sample is not None and summary.speech_end_sample is not None
        seg_start = max(0, summary.speech_start_sample - pre_samples_cfg)
        seg_end = min(total_samples, summary.speech_end_sample + post_samples_cfg)
        if config.conservative_trimming and summary.effective_thresholds.excessive_noise:
            seg_start = 0
            seg_end = total_samples
        if not (0 <= seg_start <= summary.speech_start_sample <= summary.speech_end_sample <= seg_end <= total_samples):
            raise VadError(
                "VAD_SEGMENT_INVALID",
                f"Invalid segment ordering [{seg_start}, {summary.speech_start_sample}, {summary.speech_end_sample}, {seg_end}] / {total_samples}.",
            )
        pre_ret_ms = ((summary.speech_start_sample - seg_start) / float(sample_rate)) * 1000.0
        post_ret_ms = ((seg_end - summary.speech_end_sample) / float(sample_rate)) * 1000.0
        act_dur_ms = ((summary.speech_end_sample - summary.speech_start_sample) / float(sample_rate)) * 1000.0
        status = summary.terminal_state

    sliced_pcm = raw_canonical_pcm[seg_start * bytes_per_sample : seg_end * bytes_per_sample]
    expected_len = (seg_end - seg_start) * bytes_per_sample
    if len(sliced_pcm) != expected_len:
        raise VadError("VAD_SEGMENT_INVALID", "Sliced PCM length mismatch.")

    samples_per_frame = (sample_rate * int(config.frame_duration_ms)) // 1000
    out_frames = int((seg_end - seg_start + samples_per_frame - 1) // max(1, samples_per_frame))
    retained_ms = ((seg_end - seg_start) / float(sample_rate)) * 1000.0
    truncated = any(f.value == "UTTERANCE_POSSIBLY_TRUNCATED" for f in assessment.flags)

    err_code: str | None = None
    if truncated:
        err_code = "VAD_UTTERANCE_TRUNCATED"
    elif status == DetectorState.UNCERTAIN:
        err_code = (
            "VAD_EXCESSIVE_NOISE"
            if any(f.value == "EXCESSIVE_BACKGROUND_NOISE" for f in assessment.flags)
            else "VAD_ACTIVITY_UNCERTAIN"
        )

    warnings: list[str] = []
    if truncated:
        warnings.append("Activity remained active at duration limit; segment may be truncated.")
    if status == DetectorState.UNCERTAIN:
        warnings.append("Boundary or noise estimate uncertain; bounded capture retained for review.")

    return UtteranceResult(
        utterance_id=f"utt_{uuid.uuid4().hex[:12]}",
        capture_id=capture_id,
        request_id=request_id,
        status=status,
        detector_backend=config.backend,
        source_format=source_format,
        output_format=TARGET_CAPTURE_FORMAT,
        source_frame_count=summary.total_frames,
        output_frame_count=out_frames,
        original_duration_ms=original_ms,
        retained_duration_ms=retained_ms,
        activity_duration_ms=act_dur_ms,
        speech_start_sample=summary.speech_start_sample,
        speech_end_sample=summary.speech_end_sample,
        segment_start_sample=seg_start,
        segment_end_sample=seg_end,
        noise_floor_dbfs=summary.noise_estimate.noise_floor_dbfs,
        effective_onset_threshold_dbfs=summary.effective_thresholds.onset_dbfs,
        effective_offset_threshold_dbfs=summary.effective_thresholds.offset_dbfs,
        pre_roll_retained_ms=pre_ret_ms,
        post_roll_retained_ms=post_ret_ms,
        stop_reason=stop_reason,
        quality_flags=assessment.flags,
        quality_assessment=assessment,
        complete=(not truncated and not assessment.materially_corrupted),
        usable_for_transcription=assessment.usable_for_transcription,
        review_required=assessment.review_required,
        error_code=err_code,
        message=(
            f"Retained {retained_ms:.1f} ms of {original_ms:.1f} ms captured audio "
            f"(pre-roll={pre_ret_ms:.1f} ms, post-roll={post_ret_ms:.1f} ms, state={status.value})."
        ),
        pcm_bytes=sliced_pcm,
        warnings=warnings,
    )
