"""Central VoiceCaptureManager orchestrating discovery, capture, normalization, and cleanup."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.logging_setup import LOGGER_NAMESPACE
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.voice.audio_buffer import BoundedAudioBuffer
from jarvis_lite.voice.audio_format import negotiate_capture_format
from jarvis_lite.voice.backend import AudioBackend
from jarvis_lite.voice.capture_session import ActiveCaptureSession, is_cancel_triggered
from jarvis_lite.voice.device_selection import revalidate_selected_device, select_input_device
from jarvis_lite.voice.devices import enumerate_input_devices
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import (
    TARGET_CAPTURE_FORMAT,
    AudioDeviceInfo,
    CaptureLifecycleState,
    CaptureRequest,
    CaptureResult,
    CaptureSessionInfo,
    DeviceSelectionResult,
    RecordingIndicatorSnapshot,
)
from jarvis_lite.voice.permissions import VoiceCapturePermissionService
from jarvis_lite.voice.recording_indicator import build_indicator_snapshot
from jarvis_lite.voice.resampler import normalize_pcm_to_target
from jarvis_lite.voice.signal_metrics import compute_signal_metrics
from jarvis_lite.voice.sounddevice_backend import SoundDeviceAudioBackend
from jarvis_lite.voice.vad import (
    DetectorState,
    LiveVadMonitor,
    NoiseEstimate,
    StopReason,
    VadError,
    VoiceActivityService,
)
from jarvis_lite.voice.wav_export import export_capture_wav


def _format_live_vad_label(state: DetectorState) -> str:
    labels = {
        DetectorState.IDLE: "READY",
        DetectorState.WAITING_FOR_ACTIVITY: "WAITING FOR ACTIVITY",
        DetectorState.POSSIBLE_ONSET: "ACTIVITY DETECTED",
        DetectorState.ACTIVE: "ACTIVITY DETECTED",
        DetectorState.POSSIBLE_ENDPOINT: "TRAILING SILENCE",
        DetectorState.FINALIZING: "PROCESSING AUDIO",
        DetectorState.COMPLETED: "COMPLETED",
        DetectorState.NO_ACTIVITY: "READY",
        DetectorState.UNCERTAIN: "UNCERTAIN AUDIO",
        DetectorState.CANCELLED: "CANCELLED",
        DetectorState.FAILED: "FAILED",
    }
    return labels.get(state, state.value)


class VoiceCaptureManager:
    """Thread-safe lifecycle coordinator for explicit push-to-talk and manual voice capture."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        backend: AudioBackend | None = None,
        budget_manager: ResourceBudgetManager | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._project_root = project_root
        self._backend: AudioBackend = backend or SoundDeviceAudioBackend()
        self._permission_service = VoiceCapturePermissionService(budget_manager=budget_manager)
        self._clock = clock_fn
        self._logger = logging.getLogger(LOGGER_NAMESPACE)

        self._lock = threading.RLock()
        self._closed = False
        self._selected_device: AudioDeviceInfo | None = None
        self._active_session: ActiveCaptureSession | None = None
        self._last_result: CaptureResult | None = None
        self._vad_service = VoiceActivityService(config)
        self._lifecycle_state: CaptureLifecycleState = (
            CaptureLifecycleState.IDLE
            if config.voice.capture.enabled
            else CaptureLifecycleState.DISABLED
        )

    @property
    def backend(self) -> AudioBackend:
        return self._backend

    @property
    def lifecycle_state(self) -> CaptureLifecycleState:
        with self._lock:
            return self._lifecycle_state

    @property
    def selected_device(self) -> AudioDeviceInfo | None:
        with self._lock:
            return self._selected_device

    @property
    def last_result(self) -> CaptureResult | None:
        with self._lock:
            return self._last_result

    @property
    def vad_service(self) -> VoiceActivityService:
        return self._vad_service

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._active_session is not None and self._active_session.state in {
                CaptureLifecycleState.STARTING,
                CaptureLifecycleState.RECORDING,
            }

    def update_config(self, config: JarvisConfig) -> None:
        """Apply refreshed configuration only when no recording session is active."""
        with self._lock:
            if self.is_recording:
                raise VoiceCaptureError(
                    "CAPTURE_ALREADY_ACTIVE",
                    "Cannot update voice capture configuration while a recording session is active.",
                )
            self._config = config
            self._vad_service.update_config(config)
            if not self._closed:
                self._lifecycle_state = (
                    CaptureLifecycleState.IDLE
                    if config.voice.capture.enabled
                    else CaptureLifecycleState.DISABLED
                )

    def list_microphones(self, *, include_excluded: bool = False) -> list[AudioDeviceInfo]:
        """Enumerate host input devices without activating any microphone stream."""
        if not self._backend.is_available():
            raise VoiceCaptureError(
                "AUDIO_BACKEND_UNAVAILABLE",
                f"Audio backend unavailable: {self._backend.unavailable_reason() or 'unknown'}",
            )
        return enumerate_input_devices(self._backend, include_excluded=include_excluded)

    def select_microphone(self, requested: str | None = None) -> DeviceSelectionResult:
        """Resolve and pin an input device preference for this session (read-only)."""
        devices = self.list_microphones(include_excluded=False)
        res = select_input_device(devices, requested=requested)
        if res.selected is not None:
            with self._lock:
                prev = self._selected_device
                self._selected_device = res.selected
                if prev is not None and prev.device_id != res.selected.device_id:
                    self._vad_service.invalidate_noise_calibration(
                        "device_changed", device_id=res.selected.device_id
                    )
        return res

    def use_default_microphone(self) -> DeviceSelectionResult:
        """Reset session microphone selection back to the system default input."""
        with self._lock:
            self._selected_device = None
        return self.select_microphone(requested="default")

    def get_active_session_info(self) -> CaptureSessionInfo | None:
        with self._lock:
            if self._active_session is None:
                return None
            return self._active_session.to_info()

    def get_indicator_snapshot(self) -> RecordingIndicatorSnapshot:
        """Return safe non-blocking live meter metrics for UI/CLI rendering."""
        with self._lock:
            session = self._active_session
            dev_name = (
                session.device.disambiguated_label
                if session is not None
                else (
                    self._selected_device.disambiguated_label
                    if self._selected_device is not None
                    else "Not selected"
                )
            )
            noise_est = self._vad_service.current_noise_estimate()
            if session is None:
                last_vad = "IDLE"
                if self._last_result is not None and getattr(self._last_result, "utterance", None) is not None:
                    last_vad = _format_live_vad_label(self._last_result.utterance.status)
                return RecordingIndicatorSnapshot(
                    active=False,
                    state=self._lifecycle_state,
                    elapsed_seconds=0.0,
                    rms_dbfs=-96.0,
                    peak_dbfs=-96.0,
                    is_clipping=False,
                    overflowed=False,
                    dropped_frames=0,
                    device_name=dev_name,
                    vad_state=last_vad,
                    noise_floor_dbfs=noise_est.noise_floor_dbfs,
                )
            live_vad_label = (
                _format_live_vad_label(session.live_vad.detector_state)
                if session.live_vad is not None
                else "RECORDING"
            )
            live_noise = (
                session.live_vad.noise_floor_dbfs
                if session.live_vad is not None
                else noise_est.noise_floor_dbfs
            )
            return build_indicator_snapshot(
                active=session.state
                in {CaptureLifecycleState.STARTING, CaptureLifecycleState.RECORDING},
                state=session.state,
                started_at_monotonic=session.started_at_monotonic,
                buffer=session.buffer,
                native_format=session.native_format,
                device_name=dev_name,
                silence_dbfs_threshold=self._config.voice.capture.silence_dbfs_threshold,
                clipping_threshold_ratio=self._config.voice.capture.clipping_threshold_ratio,
                vad_state=live_vad_label,
                noise_floor_dbfs=live_noise,
                clock_fn=self._clock,
            )

    def start_capture(
        self,
        request: CaptureRequest | None = None,
        *,
        input_source: TrustedInputSource = TrustedInputSource.CLI_INTERACTIVE,
    ) -> CaptureSessionInfo:
        """Validate policies, lock device identity, and begin bounded microphone capture."""
        req = request or CaptureRequest()
        with self._lock:
            if self._closed:
                raise VoiceCaptureError("CAPTURE_INVALID_STATE", "VoiceCaptureManager is closed.")
            if self._active_session is not None and self.is_recording:
                raise VoiceCaptureError(
                    "CAPTURE_ALREADY_ACTIVE",
                    "A microphone recording session is already active.",
                    remediation="Stop or cancel the active recording before starting another.",
                )

            # Clear any previous raw PCM reference when starting a fresh session unless caller holds result
            perm = self._permission_service.evaluate_capture_start(
                config=self._config,
                input_source=input_source,
                trigger_mode=req.trigger_mode,
                cancel_token=req.cancel_token,
            )
            if not perm.allowed:
                if perm.error_code == "VOICE_CAPTURE_DISABLED":
                    self._lifecycle_state = CaptureLifecycleState.DISABLED
                raise VoiceCaptureError(
                    perm.error_code or "MICROPHONE_PERMISSION_DENIED",
                    perm.message,
                    remediation=perm.remediation,
                )

            if not self._backend.is_available():
                raise VoiceCaptureError(
                    "AUDIO_BACKEND_UNAVAILABLE",
                    f"Audio backend '{self._backend.backend_name}' unavailable: {self._backend.unavailable_reason() or 'not installed'}",
                )

            # Determine target microphone cleanly without hidden fallback
            target_query = req.requested_device
            if target_query is not None:
                sel = self.select_microphone(target_query)
            elif self._selected_device is not None:
                try:
                    revalidated = revalidate_selected_device(self._backend, self._selected_device)
                    sel = DeviceSelectionResult(
                        selected=revalidated, candidates=(revalidated,), matched_by="session_pinned"
                    )
                except VoiceCaptureError as exc:
                    raise exc
            else:
                cfg_dev = (
                    self._config.voice.capture.device_id.strip()
                    or self._config.voice.capture.input_device.strip()
                )
                sel = self.select_microphone(cfg_dev or "default")

            if sel.selected is None:
                raise VoiceCaptureError(
                    sel.error_code or "MICROPHONE_NOT_FOUND",
                    sel.message or "No matching microphone available.",
                )
            device = revalidate_selected_device(self._backend, sel.selected)

            vcap = self._config.voice.capture
            max_dur = (
                float(req.max_duration_seconds)
                if req.max_duration_seconds is not None
                else float(vcap.max_duration_seconds)
            )
            min_dur = (
                float(req.min_duration_seconds)
                if req.min_duration_seconds is not None
                else float(vcap.min_duration_seconds)
            )
            max_dur = min(max_dur, float(vcap.max_duration_seconds))
            if min_dur <= 0.0:
                min_dur = float(vcap.min_duration_seconds)

            native_fmt = negotiate_capture_format(
                self._backend, device, preferred=TARGET_CAPTURE_FORMAT
            )
            block_frames = max(
                64, int(round(native_fmt.sample_rate * (vcap.frame_duration_ms / 1000.0)))
            )
            cap_bytes = max(
                native_fmt.expected_bytes(max(vcap.buffer_capacity_seconds, max_dur + 1.0)),
                native_fmt.bytes_per_frame * block_frames * 4,
            )
            buf = BoundedAudioBuffer(native_format=native_fmt, max_bytes=cap_bytes)

            want_live_vad = (
                bool(req.auto_endpoint)
                if req.auto_endpoint is not None
                else bool(self._config.voice.vad.auto_endpoint_enabled)
            )
            session = ActiveCaptureSession(
                trigger_mode=req.trigger_mode,
                device=device,
                native_format=native_fmt,
                target_format=TARGET_CAPTURE_FORMAT,
                max_duration_seconds=max_dur,
                min_duration_seconds=min_dur,
                buffer=buf,
                export_wav=req.export_wav,
                cancel_token=req.cancel_token,
                clock_fn=self._clock,
                state=CaptureLifecycleState.IDLE,
                auto_endpoint_requested=want_live_vad,
            )

            if self._config.voice.vad.enabled and want_live_vad:
                try:
                    session.live_vad = LiveVadMonitor(
                        vad_config=self._config.voice.vad,
                        native_format=native_fmt,
                        device_id=device.device_id,
                        auto_endpoint=True,
                        on_endpoint_stop=lambda sid=session.session_id: self._trigger_async_endpoint_stop(sid),
                    )
                except VadError as exc:
                    if exc.error_code == "VAD_LIVE_MODE_UNAVAILABLE":
                        session.live_mode_warnings.append(exc.message)
                    else:
                        raise

            def _on_audio_chunk(chunk: bytes, _frames: int, overflow: bool) -> None:
                if is_cancel_triggered(session.cancel_token):
                    session.cancelled = True
                    return
                session.buffer.write(chunk, stream_overflow=overflow)
                if session.live_vad is not None:
                    session.live_vad.enqueue_chunk(chunk)

            session.transition(CaptureLifecycleState.STARTING)
            self._lifecycle_state = CaptureLifecycleState.STARTING
            try:
                stream = self._backend.open_input_stream(
                    device_index=device.device_index,
                    samplerate=native_fmt.sample_rate,
                    channels=native_fmt.channels,
                    blocksize=block_frames,
                    dtype="int16",
                    callback=_on_audio_chunk,
                )
                session.stream = stream
                stream.start()
            except VoiceCaptureError as exc:
                session.error_code = exc.error_code
                session.error_message = exc.message
                session.close_stream()
                session.buffer.discard()
                session.transition(CaptureLifecycleState.FAILED)
                self._lifecycle_state = CaptureLifecycleState.FAILED
                self._active_session = None
                raise
            except Exception as exc:  # noqa: BLE001
                session.error_code = "AUDIO_STREAM_START_FAILED"
                session.error_message = str(exc)
                session.close_stream()
                session.buffer.discard()
                session.transition(CaptureLifecycleState.FAILED)
                self._lifecycle_state = CaptureLifecycleState.FAILED
                self._active_session = None
                raise VoiceCaptureError(
                    "AUDIO_STREAM_START_FAILED",
                    f"Unexpected stream startup failure: {exc}",
                ) from exc

            session.started_at_monotonic = self._clock()
            session.transition(CaptureLifecycleState.RECORDING)
            self._lifecycle_state = CaptureLifecycleState.RECORDING
            self._active_session = session

            session.arm_duration_timer(self._on_duration_timeout)
            self._logger.info(
                "Voice capture started session=%s device=%s native=%sHz/%sch",
                session.session_id,
                device.device_id,
                native_fmt.sample_rate,
                native_fmt.channels,
            )
            return session.to_info()

    def _trigger_async_endpoint_stop(self, session_id: str) -> None:
        """Dispatch stop_capture off the VAD monitor thread so thread.join() never deadlocks."""
        def _stop_worker() -> None:
            with self._lock:
                session = self._active_session
                if session is None or session.session_id != session_id:
                    return
                if session.state != CaptureLifecycleState.RECORDING:
                    return
                session.auto_endpoint_triggered = True
            try:
                self.stop_capture(auto_endpoint=True)
            except Exception:  # noqa: BLE001
                pass

        t = threading.Thread(target=_stop_worker, name="jarvis-vad-stop", daemon=True)
        t.start()

    def _on_duration_timeout(self) -> None:
        with self._lock:
            session = self._active_session
            if session is None or session.state != CaptureLifecycleState.RECORDING:
                return
            session.duration_limit_triggered = True
        try:
            self.stop_capture(auto_limit=True)
        except Exception:  # noqa: BLE001
            pass

    def stop_capture(self, *, auto_limit: bool = False, auto_endpoint: bool = False) -> CaptureResult:
        """Stop an active recording cleanly, normalize to 16 kHz mono int16, and compute metrics."""
        with self._lock:
            session = self._active_session
            if session is None or session.state not in {
                CaptureLifecycleState.RECORDING,
                CaptureLifecycleState.STARTING,
            }:
                raise VoiceCaptureError(
                    "CAPTURE_NOT_ACTIVE",
                    "No active microphone recording session to stop.",
                )

            session.transition(CaptureLifecycleState.STOPPING)
            self._lifecycle_state = CaptureLifecycleState.STOPPING
            session.stopped_at_monotonic = self._clock()
            session.close_stream()

            cancelled = session.cancelled or is_cancel_triggered(session.cancel_token)
            if cancelled:
                return self._finalize_cancelled_locked(session)

            session.transition(CaptureLifecycleState.FINALIZING)
            self._lifecycle_state = CaptureLifecycleState.FINALIZING
            raw_pcm = session.buffer.seal()
            _, dropped_frames, overflowed, _ = session.buffer.snapshot_stats()

            if not raw_pcm:
                result = CaptureResult(
                    success=False,
                    session_id=session.session_id,
                    state=CaptureLifecycleState.FAILED,
                    error_code="CAPTURE_EMPTY",
                    message="Microphone recording produced zero audio frames.",
                    remediation="Ensure microphone is unmuted and hold push-to-talk long enough to record speech.",
                    device=session.device,
                    native_format=session.native_format,
                    normalized_format=TARGET_CAPTURE_FORMAT,
                    pcm_bytes=b"",
                    overflowed=overflowed,
                    dropped_frames=dropped_frames,
                )
                session.transition(CaptureLifecycleState.FAILED)
                self._lifecycle_state = CaptureLifecycleState.IDLE
                self._active_session = None
                self._last_result = result
                return result

            norm_pcm, norm_applied = normalize_pcm_to_target(
                raw_pcm,
                session.native_format,
                TARGET_CAPTURE_FORMAT,
            )
            metrics = compute_signal_metrics(
                norm_pcm,
                TARGET_CAPTURE_FORMAT,
                silence_dbfs_threshold=self._config.voice.capture.silence_dbfs_threshold,
                clipping_threshold_ratio=self._config.voice.capture.clipping_threshold_ratio,
            )

            warnings: list[str] = list(session.live_mode_warnings)
            if overflowed or dropped_frames > 0:
                warnings.append(
                    f"Audio buffer overflow occurred ({dropped_frames} frames dropped)."
                )
            if metrics.is_silence:
                warnings.append(f"Captured signal appears silent ({metrics.rms_dbfs:.1f} dBFS).")
            if metrics.is_clipped:
                warnings.append(f"Captured signal clipped on {metrics.clipping_count} samples.")

            # Enforce hard overflow/duration failure contracts cleanly
            if metrics.duration_seconds < session.min_duration_seconds:
                result = CaptureResult(
                    success=False,
                    session_id=session.session_id,
                    state=CaptureLifecycleState.FAILED,
                    error_code="CAPTURE_TOO_SHORT",
                    message=(
                        f"Recording duration {metrics.duration_seconds:.2f}s is below minimum "
                        f"{session.min_duration_seconds:.2f}s."
                    ),
                    remediation="Hold push-to-talk slightly longer while speaking.",
                    device=session.device,
                    native_format=session.native_format,
                    normalized_format=TARGET_CAPTURE_FORMAT,
                    pcm_bytes=b"",
                    metrics=metrics,
                    duration_seconds=metrics.duration_seconds,
                    normalization_applied=norm_applied,
                    overflowed=overflowed,
                    dropped_frames=dropped_frames,
                    warnings=warnings,
                )
                session.buffer.discard()
                session.transition(CaptureLifecycleState.FAILED)
                self._lifecycle_state = CaptureLifecycleState.IDLE
                self._active_session = None
                self._last_result = result
                return result

            if overflowed or dropped_frames > 0:
                result = CaptureResult(
                    success=False,
                    session_id=session.session_id,
                    state=CaptureLifecycleState.FAILED,
                    error_code="CAPTURE_BUFFER_OVERFLOW",
                    message="Audio capture buffer overflowed or dropped input frames.",
                    remediation="Reduce recording duration or system load and try again.",
                    device=session.device,
                    native_format=session.native_format,
                    normalized_format=TARGET_CAPTURE_FORMAT,
                    pcm_bytes=b"",
                    metrics=metrics,
                    duration_seconds=metrics.duration_seconds,
                    normalization_applied=norm_applied,
                    overflowed=True,
                    dropped_frames=dropped_frames,
                    warnings=warnings,
                )
                session.buffer.discard()
                session.transition(CaptureLifecycleState.FAILED)
                self._lifecycle_state = CaptureLifecycleState.IDLE
                self._active_session = None
                self._last_result = result
                return result

            # Truncate cleanly if timer fired at exact max duration
            max_target_bytes = TARGET_CAPTURE_FORMAT.expected_bytes(session.max_duration_seconds)
            if len(norm_pcm) > max_target_bytes > 0 and auto_limit:
                norm_pcm = norm_pcm[:max_target_bytes]
                metrics = compute_signal_metrics(
                    norm_pcm,
                    TARGET_CAPTURE_FORMAT,
                    silence_dbfs_threshold=self._config.voice.capture.silence_dbfs_threshold,
                    clipping_threshold_ratio=self._config.voice.capture.clipping_threshold_ratio,
                )

            session.transition(CaptureLifecycleState.READY)
            wav_path_str: str | None = None
            eff_stop_reason = (
                StopReason.SILENCE_ENDPOINT
                if (auto_endpoint or session.auto_endpoint_triggered)
                else (
                    StopReason.MAX_DURATION_REACHED
                    if (auto_limit or session.duration_limit_triggered)
                    else StopReason.PTT_RELEASED
                )
            )
            partial_result = CaptureResult(
                success=True,
                session_id=session.session_id,
                state=CaptureLifecycleState.READY,
                error_code=(
                    "CAPTURE_DURATION_LIMIT_EXCEEDED"
                    if (auto_limit or session.duration_limit_triggered)
                    else None
                ),
                message=(
                    f"Recording stopped automatically at {session.max_duration_seconds:.1f}s limit."
                    if (auto_limit or session.duration_limit_triggered)
                    else (
                        f"Recording stopped automatically by silence endpoint ({metrics.duration_seconds:.2f}s)."
                        if eff_stop_reason == StopReason.SILENCE_ENDPOINT
                        else f"Captured {metrics.duration_seconds:.2f}s of normalized 16 kHz mono audio."
                    )
                ),
                device=session.device,
                native_format=session.native_format,
                normalized_format=TARGET_CAPTURE_FORMAT,
                pcm_bytes=norm_pcm,
                metrics=metrics,
                duration_seconds=metrics.duration_seconds,
                normalization_applied=norm_applied,
                overflowed=False,
                dropped_frames=0,
                cancelled=False,
                stop_reason=eff_stop_reason.value,
                warnings=warnings,
            )

            utterance = None
            if self._config.voice.vad.enabled:
                utterance = self._vad_service.segment_capture_result(
                    partial_result,
                    stop_reason=eff_stop_reason,
                    cancel_token=session.cancel_token,
                    reuse_noise_estimator=True,
                )
                for uw in utterance.warnings:
                    if uw not in warnings:
                        warnings.append(uw)

            if session.export_wav:
                exported = export_capture_wav(
                    partial_result,
                    config=self._config,
                    project_root=self._project_root,
                    explicit_request=True,
                )
                wav_path_str = str(exported)

            final_result = CaptureResult(
                success=True,
                session_id=partial_result.session_id,
                state=CaptureLifecycleState.READY,
                error_code=partial_result.error_code,
                message=partial_result.message,
                device=partial_result.device,
                native_format=partial_result.native_format,
                normalized_format=partial_result.normalized_format,
                pcm_bytes=partial_result.pcm_bytes,
                metrics=partial_result.metrics,
                duration_seconds=partial_result.duration_seconds,
                normalization_applied=partial_result.normalization_applied,
                overflowed=False,
                dropped_frames=0,
                cancelled=False,
                wav_path=wav_path_str,
                stop_reason=eff_stop_reason.value,
                utterance=utterance,
                warnings=list(warnings),
            )
            self._lifecycle_state = CaptureLifecycleState.READY
            self._active_session = None
            self._last_result = final_result
            self._logger.info(
                "Voice capture finalized session=%s duration=%.2fs rms_dbfs=%.1f norm=%s wav_saved=%s",
                final_result.session_id,
                final_result.duration_seconds,
                metrics.rms_dbfs,
                norm_applied,
                bool(wav_path_str),
            )
            return final_result

    def _finalize_cancelled_locked(self, session: ActiveCaptureSession) -> CaptureResult:
        session.cancelled = True
        session.close_stream()
        session.buffer.discard()
        if session.state not in {CaptureLifecycleState.CANCELLED, CaptureLifecycleState.CLOSED}:
            session.state = validate_or_force_cancel(session.state)
        result = CaptureResult(
            success=False,
            session_id=session.session_id,
            state=CaptureLifecycleState.CANCELLED,
            error_code="CAPTURE_CANCELLED",
            message="Voice recording cancelled and temporary audio buffer discarded.",
            device=session.device,
            native_format=session.native_format,
            normalized_format=TARGET_CAPTURE_FORMAT,
            pcm_bytes=b"",
            cancelled=True,
        )
        self._lifecycle_state = CaptureLifecycleState.IDLE
        self._active_session = None
        self._last_result = result
        return result

    def cancel_capture(self) -> CaptureResult | None:
        """Immediately abort an active recording and discard buffered audio."""
        with self._lock:
            session = self._active_session
            if session is None:
                return None
            return self._finalize_cancelled_locked(session)

    def discard_last_recording(self) -> bool:
        """Discard any retained PCM audio buffer in memory cleanly."""
        with self._lock:
            discarded = False
            if self._active_session is not None:
                self._finalize_cancelled_locked(self._active_session)
                discarded = True
            if self._last_result is not None and (
                self._last_result.pcm_bytes or getattr(self._last_result, "utterance", None) is not None
            ):
                self._last_result = CaptureResult(
                    success=self._last_result.success,
                    session_id=self._last_result.session_id,
                    state=CaptureLifecycleState.DISCARDED,
                    error_code=self._last_result.error_code,
                    message="Temporary captured audio discarded from memory.",
                    device=self._last_result.device,
                    native_format=self._last_result.native_format,
                    normalized_format=self._last_result.normalized_format,
                    pcm_bytes=b"",
                    metrics=self._last_result.metrics,
                    duration_seconds=self._last_result.duration_seconds,
                    normalization_applied=self._last_result.normalization_applied,
                    cancelled=self._last_result.cancelled,
                    wav_path=self._last_result.wav_path,
                    stop_reason=self._last_result.stop_reason,
                    utterance=None,
                    warnings=list(self._last_result.warnings),
                )
                self._lifecycle_state = CaptureLifecycleState.IDLE
                discarded = True
            return discarded

    def calibrate_quiet_room(
        self,
        *,
        seconds: float = 0.8,
        requested_device: str | None = None,
        cancel_token: Any = None,
        input_source: TrustedInputSource = TrustedInputSource.CLI_INTERACTIVE,
    ) -> NoiseEstimate:
        """Run an explicit bounded quiet-room statistical noise calibration (discards audio immediately)."""
        dur = max(0.5, min(1.0, float(seconds)))
        res = self.capture_for_duration(
            seconds=dur,
            requested_device=requested_device,
            trigger_mode="test_mic",
            export_wav=False,
            cancel_token=cancel_token,
            input_source=input_source,
        )
        if res.cancelled:
            raise VoiceCaptureError("CAPTURE_CANCELLED", "Quiet-room noise calibration cancelled.")
        fmt = res.normalized_format or TARGET_CAPTURE_FORMAT
        dev_id = res.device.device_id if res.device is not None else ""
        try:
            return self._vad_service.calibrate_noise_from_pcm(
                res.pcm_bytes, audio_format=fmt, device_id=dev_id
            )
        finally:
            self.discard_last_recording()

    def capture_for_duration(
        self,
        *,
        seconds: float,
        requested_device: str | None = None,
        trigger_mode: str = "test_mic",
        export_wav: bool = False,
        cancel_token: Any = None,
        input_source: TrustedInputSource = TrustedInputSource.CLI_INTERACTIVE,
    ) -> CaptureResult:
        """Run a synchronous bounded capture for the specified duration cleanly."""
        self.start_capture(
            CaptureRequest(
                trigger_mode=trigger_mode,
                requested_device=requested_device,
                max_duration_seconds=seconds,
                export_wav=export_wav,
                cancel_token=cancel_token,
            ),
            input_source=input_source,
        )
        deadline = self._clock() + max(0.05, float(seconds))
        while self._clock() < deadline:
            if is_cancel_triggered(cancel_token):
                cancelled = self.cancel_capture()
                if cancelled is not None:
                    return cancelled
                raise VoiceCaptureError("CAPTURE_CANCELLED", "Capture cancelled by caller.")
            if not self.is_recording:
                break
            time.sleep(0.02)

        with self._lock:
            if self.is_recording:
                return self.stop_capture(auto_limit=False)
            if self._last_result is not None:
                return self._last_result
        raise VoiceCaptureError(
            "CAPTURE_FAILED" if False else "CAPTURE_EMPTY", "Capture completed with no result."
        )

    def shutdown(self) -> None:
        """Stop any active recording, close native streams, and discard retained PCM memory."""
        with self._lock:
            if self._active_session is not None:
                try:
                    self._finalize_cancelled_locked(self._active_session)
                except Exception:  # noqa: BLE001
                    pass
            self.discard_last_recording()
            self._lifecycle_state = CaptureLifecycleState.CLOSED
            self._closed = True


def validate_or_force_cancel(state: CaptureLifecycleState) -> CaptureLifecycleState:
    if state in {
        CaptureLifecycleState.STARTING,
        CaptureLifecycleState.RECORDING,
        CaptureLifecycleState.STOPPING,
        CaptureLifecycleState.FINALIZING,
    }:
        return CaptureLifecycleState.CANCELLED
    return CaptureLifecycleState.CANCELLED
