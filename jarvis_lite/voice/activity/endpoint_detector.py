"""Frame-by-frame onset confirmation, pause preservation, and trailing silence endpointing."""

from __future__ import annotations

import math
from dataclasses import dataclass

from jarvis_lite.config.schema import VoiceVadConfig
from jarvis_lite.voice.activity.energy_detector import compute_frame_features
from jarvis_lite.voice.activity.models import (
    ActivityClass,
    AudioFrame,
    DetectorState,
    EffectiveThresholds,
    FrameFeatures,
    NoiseEstimate,
    VADDecision,
)
from jarvis_lite.voice.activity.noise_estimator import AdaptiveNoiseEstimator
from jarvis_lite.voice.activity.ring_buffer import PreRollRingBuffer
from jarvis_lite.voice.activity.state_machine import transition_detector_state
from jarvis_lite.voice.activity.threshold_policy import resolve_effective_thresholds


@dataclass
class EndpointSummary:
    """Authoritative timeline summary after processing all frames."""

    terminal_state: DetectorState
    speech_detected: bool
    speech_start_sample: int | None
    speech_end_sample: int | None
    active_frame_count: int
    total_frames: int
    total_samples: int
    endpoint_triggered: bool
    initial_timeout_triggered: bool
    had_clipping: bool
    max_rms_dbfs: float
    max_peak_dbfs: float
    noise_estimate: NoiseEstimate
    effective_thresholds: EffectiveThresholds
    excessive_noise_frames: int
    boundary_uncertain: bool


class EndpointDetector:
    """Streaming-capable deterministic VAD state machine with hysteresis and pre-roll."""

    def __init__(
        self,
        config: VoiceVadConfig,
        *,
        sample_rate: int = 16000,
        noise_estimator: AdaptiveNoiseEstimator | None = None,
        device_id: str = "",
    ) -> None:
        self._cfg = config
        self._sample_rate = sample_rate
        self._frame_ms = int(config.frame_duration_ms)
        self._samples_per_frame = (sample_rate * self._frame_ms) // 1000
        self._onset_req_frames = max(1, int(math.ceil(config.onset_confirmation_ms / float(self._frame_ms))))
        self._trailing_req_frames = max(1, int(math.ceil(config.trailing_silence_ms / float(self._frame_ms))))
        self._initial_timeout_frames = max(1, int(math.ceil(config.initial_activity_timeout_ms / float(self._frame_ms))))
        self._min_active_samples = max(1, (sample_rate * int(config.minimum_activity_ms)) // 1000)

        pre_roll_frames = int(math.ceil(config.pre_roll_ms / float(self._frame_ms)))
        self._ring = PreRollRingBuffer(max_frames=pre_roll_frames)
        self._noise = noise_estimator or AdaptiveNoiseEstimator(
            history_frames=config.noise_history_frames,
            device_id=device_id,
        )
        if device_id:
            self._noise.ensure_device(device_id)

        self._state = DetectorState.WAITING_FOR_ACTIVITY
        self._candidate_frames: list[AudioFrame] = []
        self._candidate_start_sample: int | None = None
        self._speech_start_sample: int | None = None
        self._last_active_end_sample: int | None = None
        self._trailing_silence_frames = 0
        self._active_frame_count = 0
        self._waiting_quiet_frames = 0
        self._total_frames = 0
        self._total_samples = 0
        self._endpoint_triggered = False
        self._initial_timeout_triggered = False
        self._had_clipping = False
        self._max_rms_dbfs = -120.0
        self._max_peak_dbfs = -120.0
        self._excessive_noise_frames = 0
        self._last_thresholds = resolve_effective_thresholds(config, self._noise.current_estimate())

    @property
    def state(self) -> DetectorState:
        return self._state

    @property
    def current_thresholds(self) -> EffectiveThresholds:
        return self._last_thresholds

    @property
    def current_noise_estimate(self) -> NoiseEstimate:
        return self._noise.current_estimate()

    @property
    def ring_buffer_bytes(self) -> int:
        return sum(len(f.pcm_payload) for f in self._ring.snapshot_frames())

    def process_frame(self, frame: AudioFrame) -> tuple[FrameFeatures, VADDecision]:
        """Analyze one AudioFrame, advance state transitions safely, and return features + decision."""
        self._total_frames += 1
        self._total_samples = max(self._total_samples, frame.end_sample)

        noise_est = self._noise.current_estimate()
        feat = compute_frame_features(
            frame,
            noise_floor_dbfs=noise_est.noise_floor_dbfs,
        )
        if feat.rms_dbfs > self._max_rms_dbfs:
            self._max_rms_dbfs = feat.rms_dbfs
        if feat.peak_dbfs > self._max_peak_dbfs:
            self._max_peak_dbfs = feat.peak_dbfs
        if feat.clipping_count > 0:
            self._had_clipping = True

        # Do not include trailing unaligned partial frames in adaptive noise stats
        if frame.is_partial:
            act_class = (
                ActivityClass.ACTIVE_CANDIDATE
                if feat.rms_dbfs >= self._last_thresholds.offset_dbfs
                else ActivityClass.QUIET
            )
            if self._state in {DetectorState.ACTIVE, DetectorState.POSSIBLE_ENDPOINT} and act_class == ActivityClass.ACTIVE_CANDIDATE:
                self._last_active_end_sample = frame.end_sample
            return feat, VADDecision(
                frame_index=frame.frame_index,
                activity_class=act_class,
                onset_threshold_dbfs=self._last_thresholds.onset_dbfs,
                offset_threshold_dbfs=self._last_thresholds.offset_dbfs,
                detector_state=self._state,
                reason="partial_tail_frame",
            )

        thresholds = resolve_effective_thresholds(self._cfg, noise_est)
        self._last_thresholds = thresholds
        if thresholds.excessive_noise:
            self._excessive_noise_frames += 1

        # Classify current frame using hysteresis thresholds.
        if self._state in {DetectorState.ACTIVE, DetectorState.POSSIBLE_ENDPOINT}:
            is_active = feat.rms_dbfs >= thresholds.offset_dbfs
        else:
            is_active = feat.rms_dbfs >= thresholds.onset_dbfs

        act_class = ActivityClass.UNCERTAIN if thresholds.excessive_noise else (
            ActivityClass.ACTIVE_CANDIDATE if is_active else ActivityClass.QUIET
        )
        reason = "quiet_frame"

        if self._state == DetectorState.WAITING_FOR_ACTIVITY:
            if is_active:
                self._state = transition_detector_state(self._state, DetectorState.POSSIBLE_ONSET)
                self._candidate_frames = [frame]
                self._candidate_start_sample = frame.start_sample
                reason = "onset_candidate_started"
                if len(self._candidate_frames) >= self._onset_req_frames:
                    self._promote_candidate_to_active()
                    reason = "onset_confirmed_immediately"
            else:
                self._ring.push(frame)
                self._waiting_quiet_frames += 1
                self._noise.observe_quiet_frame(
                    feat.rms_dbfs,
                    clipping_count=feat.clipping_count,
                    allow_update=True,
                )
                if self._waiting_quiet_frames >= self._initial_timeout_frames:
                    self._initial_timeout_triggered = True
                    reason = "initial_activity_timeout_reached"

        elif self._state == DetectorState.POSSIBLE_ONSET:
            if is_active:
                self._candidate_frames.append(frame)
                reason = "onset_candidate_continuing"
                if len(self._candidate_frames) >= self._onset_req_frames:
                    self._promote_candidate_to_active()
                    reason = "onset_confirmed"
            else:
                # Transient click rejected: preserve candidate frames cleanly in pre-roll ring.
                for cf in self._candidate_frames:
                    self._ring.push(cf)
                self._candidate_frames.clear()
                self._candidate_start_sample = None
                self._ring.push(frame)
                self._state = transition_detector_state(self._state, DetectorState.WAITING_FOR_ACTIVITY)
                reason = "transient_impulse_rejected"

        elif self._state == DetectorState.ACTIVE:
            if is_active:
                self._active_frame_count += 1
                self._last_active_end_sample = frame.end_sample
                self._trailing_silence_frames = 0
                reason = "active_speech_continuing"
            else:
                self._state = transition_detector_state(self._state, DetectorState.POSSIBLE_ENDPOINT)
                self._trailing_silence_frames = 1
                reason = "trailing_silence_started"

        elif self._state == DetectorState.POSSIBLE_ENDPOINT:
            if is_active:
                self._state = transition_detector_state(self._state, DetectorState.ACTIVE)
                self._active_frame_count += 1
                self._last_active_end_sample = frame.end_sample
                self._trailing_silence_frames = 0
                reason = "activity_resumed_after_pause"
            else:
                self._trailing_silence_frames += 1
                # Allow slow quiet noise tracking once deep in trailing pause without polluting active frames.
                if self._trailing_silence_frames >= 5:
                    self._noise.observe_quiet_frame(
                        feat.rms_dbfs,
                        clipping_count=feat.clipping_count,
                        allow_update=True,
                    )
                if self._trailing_silence_frames >= self._trailing_req_frames and self._has_minimum_activity():
                    self._endpoint_triggered = True
                    reason = "trailing_silence_endpoint_confirmed"
                else:
                    reason = "trailing_silence_continuing"

        return feat, VADDecision(
            frame_index=frame.frame_index,
            activity_class=act_class,
            onset_threshold_dbfs=thresholds.onset_dbfs,
            offset_threshold_dbfs=thresholds.offset_dbfs,
            detector_state=self._state,
            reason=reason,
        )

    def _promote_candidate_to_active(self) -> None:
        self._state = transition_detector_state(self._state, DetectorState.ACTIVE)
        # Anchor start timestamp at candidate onset, not confirmation frame.
        if self._speech_start_sample is None and self._candidate_start_sample is not None:
            self._speech_start_sample = self._candidate_start_sample
        self._active_frame_count += len(self._candidate_frames)
        if self._candidate_frames:
            self._last_active_end_sample = self._candidate_frames[-1].end_sample
        self._candidate_frames.clear()
        self._trailing_silence_frames = 0

    def _has_minimum_activity(self) -> bool:
        if self._speech_start_sample is None or self._last_active_end_sample is None:
            return False
        return (self._last_active_end_sample - self._speech_start_sample) >= self._min_active_samples

    def finalize_summary(self) -> EndpointSummary:
        """Produce authoritative segment boundary & quality summary from observed frames."""
        noise_est = self._noise.current_estimate()
        thresholds = resolve_effective_thresholds(self._cfg, noise_est)
        speech_detected = self._speech_start_sample is not None and self._last_active_end_sample is not None

        if self._state in {
            DetectorState.ACTIVE,
            DetectorState.POSSIBLE_ENDPOINT,
            DetectorState.POSSIBLE_ONSET,
            DetectorState.WAITING_FOR_ACTIVITY,
        }:
            self._state = transition_detector_state(self._state, DetectorState.FINALIZING)

        if not speech_detected:
            # Conservative check: did an unconfirmed candidate or near-threshold audio occur?
            near_threshold = self._max_peak_dbfs >= (thresholds.offset_dbfs - 4.0) or bool(self._candidate_frames)
            terminal = DetectorState.UNCERTAIN if near_threshold else DetectorState.NO_ACTIVITY
            boundary_uncertain = near_threshold or thresholds.excessive_noise
        else:
            min_ok = self._has_minimum_activity()
            if not min_ok:
                terminal = DetectorState.UNCERTAIN
                boundary_uncertain = True
            elif thresholds.excessive_noise:
                terminal = DetectorState.UNCERTAIN
                boundary_uncertain = True
            else:
                terminal = DetectorState.COMPLETED
                boundary_uncertain = not noise_est.reliable

        self._state = transition_detector_state(self._state, terminal)
        return EndpointSummary(
            terminal_state=terminal,
            speech_detected=speech_detected,
            speech_start_sample=self._speech_start_sample,
            speech_end_sample=self._last_active_end_sample,
            active_frame_count=self._active_frame_count,
            total_frames=self._total_frames,
            total_samples=self._total_samples,
            endpoint_triggered=self._endpoint_triggered,
            initial_timeout_triggered=self._initial_timeout_triggered,
            had_clipping=self._had_clipping,
            max_rms_dbfs=self._max_rms_dbfs,
            max_peak_dbfs=self._max_peak_dbfs,
            noise_estimate=noise_est,
            effective_thresholds=thresholds,
            excessive_noise_frames=self._excessive_noise_frames,
            boundary_uncertain=boundary_uncertain,
        )

    def clear_buffers(self) -> None:
        self._ring.clear()
        self._candidate_frames.clear()
