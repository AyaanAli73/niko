"""VoiceActivityService and non-blocking live Mode B VAD monitor."""

from __future__ import annotations

import queue
import threading
import uuid
from collections.abc import Callable
from typing import Any

from jarvis_lite.config.schema import JarvisConfig, VoiceVadConfig
from jarvis_lite.voice.activity.endpoint_detector import EndpointDetector
from jarvis_lite.voice.activity.errors import VadError
from jarvis_lite.voice.activity.frame_splitter import FrameSplitter
from jarvis_lite.voice.activity.models import (
    AudioQualityAssessment,
    AudioQualityFlag,
    DetectorState,
    NoiseEstimate,
    StopReason,
    UtteranceResult,
)
from jarvis_lite.voice.activity.noise_estimator import AdaptiveNoiseEstimator
from jarvis_lite.voice.activity.quality_assessment import assess_utterance_quality
from jarvis_lite.voice.activity.segment_builder import build_utterance_segment
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.models import (
    TARGET_CAPTURE_FORMAT,
    AudioFormat,
    CaptureLifecycleState,
    CaptureResult,
)


class LiveVadMonitor:
    """Wait-free producer queue consumer running Mode B live endpointing outside PortAudio callbacks."""

    def __init__(
        self,
        *,
        vad_config: VoiceVadConfig,
        native_format: AudioFormat,
        device_id: str = "",
        auto_endpoint: bool = True,
        on_endpoint_stop: Callable[[], None] | None = None,
        queue_capacity: int = 128,
    ) -> None:
        if (
            native_format.sample_rate != TARGET_CAPTURE_FORMAT.sample_rate
            or native_format.channels != TARGET_CAPTURE_FORMAT.channels
            or native_format.sample_width_bytes != TARGET_CAPTURE_FORMAT.sample_width_bytes
        ):
            raise VadError(
                "VAD_LIVE_MODE_UNAVAILABLE",
                (
                    f"Live Mode B endpointing requires direct canonical 16000 Hz mono capture; "
                    f"current stream is {native_format.sample_rate} Hz / {native_format.channels} ch. "
                    "Using post-capture Mode A segmentation instead."
                ),
            )
        self._cfg = vad_config
        self._auto_endpoint = auto_endpoint
        self._on_endpoint_stop = on_endpoint_stop
        self._splitter = FrameSplitter(audio_format=native_format, frame_duration_ms=vad_config.frame_duration_ms)
        self._detector = EndpointDetector(vad_config, sample_rate=native_format.sample_rate, device_id=device_id)
        self._queue: queue.Queue[bytes | None] = queue.Queue(maxsize=max(16, queue_capacity))
        self._queue_overflows = 0
        self._endpoint_fired = False
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._run, name="jarvis-vad-live", daemon=True)
        self._thread.start()

    @property
    def queue_overflows(self) -> int:
        return self._queue_overflows

    @property
    def detector_state(self) -> DetectorState:
        return self._detector.state

    @property
    def noise_floor_dbfs(self) -> float | None:
        return self._detector.current_noise_estimate.noise_floor_dbfs

    def enqueue_chunk(self, chunk: bytes) -> None:
        """Non-blocking callback-safe PCM handoff; never blocks audio stream."""
        if self._stopped.is_set() or not chunk:
            return
        try:
            self._queue.put_nowait(chunk)
        except queue.Full:
            self._queue_overflows += 1

    def _run(self) -> None:
        while not self._stopped.is_set():
            try:
                item = self._queue.get(timeout=0.05)
            except queue.Empty:
                continue
            if item is None:
                break
            try:
                frames = self._splitter.feed(item)
                for fr in frames:
                    _, dec = self._detector.process_frame(fr)
                    if (
                        self._auto_endpoint
                        and not self._endpoint_fired
                        and dec.reason == "trailing_silence_endpoint_confirmed"
                    ):
                        self._endpoint_fired = True
                        if self._on_endpoint_stop is not None:
                            self._on_endpoint_stop()
            except Exception:  # noqa: BLE001
                break

    def close(self) -> None:
        self._stopped.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        if self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._detector.clear_buffers()


class VoiceActivityService:
    """Authoritative post-capture segmentation and noise calibration coordinator."""

    def __init__(self, config: JarvisConfig) -> None:
        self._config = config
        self._noise_estimator = AdaptiveNoiseEstimator(
            history_frames=config.voice.vad.noise_history_frames
        )

    @property
    def vad_config(self) -> VoiceVadConfig:
        return self._config.voice.vad

    def update_config(self, config: JarvisConfig) -> None:
        self._config = config

    def invalidate_noise_calibration(self, reason: str, *, device_id: str = "") -> None:
        self._noise_estimator.invalidate(reason, device_id=device_id)

    def current_noise_estimate(self) -> NoiseEstimate:
        return self._noise_estimator.current_estimate()

    def calibrate_noise_from_pcm(
        self,
        pcm_bytes: bytes,
        *,
        audio_format: AudioFormat = TARGET_CAPTURE_FORMAT,
        device_id: str = "",
    ) -> NoiseEstimate:
        """Compute bounded quiet-room statistical noise floor without saving PCM."""
        vcfg = self.vad_config
        if not vcfg.enabled:
            raise VadError("VAD_DISABLED", "Voice activity detection is disabled in configuration.")

        self._noise_estimator.invalidate("explicit_quiet_calibration", device_id=device_id)
        splitter = FrameSplitter(audio_format=audio_format, frame_duration_ms=vcfg.frame_duration_ms)
        from jarvis_lite.voice.activity.energy_detector import compute_frame_features

        for fr in splitter.feed(pcm_bytes):
            feat = compute_frame_features(fr)
            self._noise_estimator.observe_quiet_frame(
                feat.rms_dbfs,
                clipping_count=feat.clipping_count,
                allow_update=True,
            )
        return self._noise_estimator.current_estimate()

    def analyze_pcm(
        self,
        pcm_bytes: bytes,
        *,
        audio_format: AudioFormat = TARGET_CAPTURE_FORMAT,
        source_format: AudioFormat | None = None,
        capture_id: str = "",
        request_id: str = "",
        device_id: str = "",
        stop_reason: StopReason = StopReason.PTT_RELEASED,
        overflowed: bool = False,
        cancelled: bool = False,
        cancel_token: Any = None,
        reuse_noise_estimator: bool = False,
    ) -> UtteranceResult:
        """Segment canonical 16 kHz mono int16 PCM cleanly without touching audio hardware."""
        vcfg = self.vad_config
        if not vcfg.enabled:
            raise VadError("VAD_DISABLED", "Voice activity detection is disabled in configuration.")

        cid = capture_id or f"cap_{uuid.uuid4().hex[:10]}"
        rid = request_id or f"req_{uuid.uuid4().hex[:10]}"
        src_fmt = source_format or audio_format

        if cancelled or is_cancel_triggered(cancel_token):
            assess = AudioQualityAssessment(
                flags=(AudioQualityFlag.INCOMPLETE_CAPTURE,),
                usable_for_transcription=False,
                review_required=False,
                materially_corrupted=True,
                estimated_snr_db=None,
                summary="Cancelled before segmentation.",
            )
            return UtteranceResult(
                utterance_id=f"utt_{uuid.uuid4().hex[:12]}",
                capture_id=cid,
                request_id=rid,
                status=DetectorState.CANCELLED,
                detector_backend=vcfg.backend,
                source_format=src_fmt,
                output_format=TARGET_CAPTURE_FORMAT,
                source_frame_count=0,
                output_frame_count=0,
                original_duration_ms=0.0,
                retained_duration_ms=0.0,
                activity_duration_ms=0.0,
                speech_start_sample=None,
                speech_end_sample=None,
                segment_start_sample=0,
                segment_end_sample=0,
                noise_floor_dbfs=None,
                effective_onset_threshold_dbfs=vcfg.fixed_onset_dbfs,
                effective_offset_threshold_dbfs=vcfg.fixed_offset_dbfs,
                pre_roll_retained_ms=0.0,
                post_roll_retained_ms=0.0,
                stop_reason=StopReason.USER_CANCELLED,
                quality_flags=assess.flags,
                quality_assessment=assess,
                complete=False,
                usable_for_transcription=False,
                review_required=False,
                error_code="VAD_CANCELLED",
                message="Voice activity segmentation cancelled.",
                pcm_bytes=b"",
            )

        splitter = FrameSplitter(audio_format=audio_format, frame_duration_ms=vcfg.frame_duration_ms)
        if reuse_noise_estimator:
            device_changed = self._noise_estimator.ensure_device(device_id)
            detector = EndpointDetector(
                vcfg,
                sample_rate=audio_format.sample_rate,
                noise_estimator=self._noise_estimator,
                device_id=device_id,
            )
        else:
            device_changed = False
            detector = EndpointDetector(vcfg, sample_rate=audio_format.sample_rate, device_id=device_id)

        try:
            for fr in splitter.feed(pcm_bytes):
                if is_cancel_triggered(cancel_token):
                    detector.clear_buffers()
                    return self.analyze_pcm(
                        b"",
                        audio_format=audio_format,
                        source_format=src_fmt,
                        capture_id=cid,
                        request_id=rid,
                        cancelled=True,
                    )
                detector.process_frame(fr)

            tail = splitter.flush_partial()
            if tail is not None:
                detector.process_frame(tail)

            summary = detector.finalize_summary()
            eff_stop = stop_reason
            if stop_reason == StopReason.PTT_RELEASED and summary.endpoint_triggered:
                # Report detected silence endpoint cleanly in post-capture analysis when explicit or timed out
                pass
            if not summary.speech_detected and summary.initial_timeout_triggered and stop_reason == StopReason.PTT_RELEASED:
                eff_stop = StopReason.INITIAL_ACTIVITY_TIMEOUT

            act_ms = (
                ((summary.speech_end_sample - summary.speech_start_sample) / float(audio_format.sample_rate)) * 1000.0
                if (summary.speech_start_sample is not None and summary.speech_end_sample is not None)
                else 0.0
            )
            assess = assess_utterance_quality(
                config=vcfg,
                summary=summary,
                stop_reason=eff_stop,
                overflowed=overflowed,
                device_changed=device_changed,
                cancelled=False,
                activity_duration_ms=act_ms,
            )
            return build_utterance_segment(
                raw_canonical_pcm=pcm_bytes,
                capture_id=cid,
                request_id=rid,
                source_format=src_fmt,
                config=vcfg,
                summary=summary,
                assessment=assess,
                stop_reason=eff_stop,
            )
        finally:
            detector.clear_buffers()

    def segment_capture_result(
        self,
        capture_result: CaptureResult,
        *,
        stop_reason: StopReason | None = None,
        cancel_token: Any = None,
        reuse_noise_estimator: bool = True,
    ) -> UtteranceResult:
        """Validate a Part 6.1 CaptureResult and emit a transcription-ready UtteranceResult."""
        inferred_stop = stop_reason
        if inferred_stop is None:
            if capture_result.cancelled or capture_result.state == CaptureLifecycleState.CANCELLED:
                inferred_stop = StopReason.USER_CANCELLED
            elif capture_result.overflowed or capture_result.error_code == "CAPTURE_BUFFER_OVERFLOW":
                inferred_stop = StopReason.INPUT_OVERFLOW
            elif capture_result.error_code == "CAPTURE_DURATION_LIMIT_EXCEEDED":
                inferred_stop = StopReason.MAX_DURATION_REACHED
            elif capture_result.error_code == "MICROPHONE_DISCONNECTED":
                inferred_stop = StopReason.DEVICE_DISCONNECTED
            else:
                inferred_stop = StopReason.PTT_RELEASED

        fmt = capture_result.normalized_format or TARGET_CAPTURE_FORMAT
        src_fmt = capture_result.native_format or fmt
        dev_id = capture_result.device.device_id if capture_result.device is not None else ""
        return self.analyze_pcm(
            capture_result.pcm_bytes,
            audio_format=fmt,
            source_format=src_fmt,
            capture_id=capture_result.session_id,
            device_id=dev_id,
            stop_reason=inferred_stop,
            overflowed=capture_result.overflowed,
            cancelled=capture_result.cancelled or capture_result.state in {
                CaptureLifecycleState.CANCELLED,
                CaptureLifecycleState.DISCARDED,
            },
            cancel_token=cancel_token,
            reuse_noise_estimator=reuse_noise_estimator,
        )
