"""Thread-safe SpeechRecognitionService orchestrating STT lifecycle, privacy, and Utterance/Capture inputs."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.activity.models import UtteranceResult
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat, CaptureResult
from jarvis_lite.voice.recognition.asset_manager import verify_stt_assets
from jarvis_lite.voice.recognition.fallback_policy import (
    detect_critical_provider_conflict,
    evaluate_provider_fallback,
)
from jarvis_lite.voice.recognition.models import (
    RecognitionRequest,
    SttAssetVerificationReport,
    SttLifecycleState,
    TranscriptResult,
    TranscriptStatus,
)
from jarvis_lite.voice.recognition.provider import (
    BaseSpeechRecognitionProvider,
    DisabledSpeechProvider,
    WhisperCppProvider,
)
from jarvis_lite.voice.recognition.provider_policy import ProviderDescriptor
from jarvis_lite.voice.recognition.provider_registry import SpeechProviderRegistry
from jarvis_lite.voice.recognition.provider_selection import (
    ProviderSelectionController,
    ProviderSelectionResult,
)


class SpeechRecognitionService:
    """Managed single-flight offline speech recognition coordinator (no autonomous execution)."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        budget_manager: ResourceBudgetManager,
        provider: BaseSpeechRecognitionProvider | None = None,
        qwen_service: Any = None,
        heavy_coordinator: HeavyWorkerCoordinator | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._budget_manager = budget_manager
        self._qwen_service = qwen_service
        self._coordinator = heavy_coordinator
        self._logger = logger or logging.getLogger("jarvis_lite.voice.stt")
        self._lock = threading.RLock()
        self._in_flight_lock = threading.Lock()
        self._state = SttLifecycleState.DISABLED if not config.voice.stt.enabled else SttLifecycleState.ASSETS_MISSING
        self._last_result_meta: dict[str, Any] | None = None
        self._provider_registry = SpeechProviderRegistry(config=config, project_root=self._project_root)
        self._provider_selector = ProviderSelectionController(
            config=config,
            project_root=self._project_root,
            budget_manager=budget_manager,
            registry=self._provider_registry,
            qwen_service=qwen_service,
            heavy_coordinator=heavy_coordinator,
        )
        self._fallback_provider: BaseSpeechRecognitionProvider | None = None

        if provider is not None:
            self._provider = provider
        elif not config.voice.stt.enabled and not config.voice.vosk.enabled:
            self._provider = DisabledSpeechProvider()
        else:
            default_pid = (config.voice.providers.default or "whisper_cpp").strip().lower()
            try:
                self._provider = self._provider_selector.build_provider(default_pid, allow_disabled=True)
            except Exception:  # noqa: BLE001
                self._provider = (
                    WhisperCppProvider(
                        config=config,
                        project_root=self._project_root,
                        budget_manager=budget_manager,
                        qwen_service=qwen_service,
                        heavy_coordinator=heavy_coordinator,
                    )
                    if config.voice.stt.enabled
                    else DisabledSpeechProvider()
                )

        self.refresh_readiness(deep_hash_verify=False)

    @property
    def state(self) -> SttLifecycleState:
        with self._lock:
            return self._state

    @property
    def provider(self) -> BaseSpeechRecognitionProvider:
        return self._provider

    @property
    def provider_registry(self) -> SpeechProviderRegistry:
        return self._provider_registry

    def set_fallback_provider(self, provider: BaseSpeechRecognitionProvider | None) -> None:
        with self._lock:
            self._fallback_provider = provider

    def list_providers(self) -> list[ProviderDescriptor]:
        return self._provider_registry.list_providers()

    def switch_provider(
        self,
        provider_id: str,
        *,
        requested_language: str | None = None,
        explicit_approval: bool = True,
    ) -> ProviderSelectionResult:
        in_flight = not self._in_flight_lock.acquire(blocking=False)
        if not in_flight:
            self._in_flight_lock.release()
        new_provider, result = self._provider_selector.select_provider(
            provider_id=provider_id,
            current_provider=self._provider,
            requested_language=requested_language,
            recognition_active=in_flight,
            explicit_approval=explicit_approval,
        )
        with self._lock:
            self._provider = new_provider
        self.refresh_readiness(deep_hash_verify=False)
        return result

    def _set_state(self, new_state: SttLifecycleState) -> None:
        with self._lock:
            self._state = new_state

    def refresh_readiness(self, *, deep_hash_verify: bool = False) -> SttLifecycleState:
        if not self._config.voice.stt.enabled:
            self._set_state(SttLifecycleState.DISABLED)
            return SttLifecycleState.DISABLED
        if self._provider.provider_id == "fake_whisper_cpp":
            st = SttLifecycleState.READY if self._provider.is_available() else SttLifecycleState.DISABLED
            self._set_state(st)
            return st
        rep = verify_stt_assets(
            config=self._config.voice.stt,
            project_root=self._project_root,
            deep_hash_verify=deep_hash_verify,
        )
        st = SttLifecycleState.READY if rep.verified else SttLifecycleState.ASSETS_MISSING
        self._set_state(st)
        return st

    def is_available(self) -> bool:
        return self._config.voice.stt.enabled and self._provider.is_available()

    def verify_assets(self, *, deep_hash_verify: bool = True) -> SttAssetVerificationReport:
        return verify_stt_assets(
            config=self._config.voice.stt,
            project_root=self._project_root,
            deep_hash_verify=deep_hash_verify,
        )

    def transcribe_pcm(
        self,
        *,
        pcm_bytes: bytes,
        audio_format: AudioFormat = TARGET_CAPTURE_FORMAT,
        language: str | None = None,
        capture_id: str = "",
        utterance_id: str = "",
        request_id: str = "",
        utterance_segment_start_ms: int = 0,
        vad_quality_flags: tuple[str, ...] = (),
        vad_uncertain: bool = False,
        vad_no_speech: bool = False,
        allow_temporary_wav: bool | None = None,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
    ) -> TranscriptResult:
        req = RecognitionRequest(
            pcm_bytes=pcm_bytes,
            audio_format=audio_format,
            capture_id=capture_id or f"cap_{uuid.uuid4().hex[:8]}",
            utterance_id=utterance_id or f"utt_{uuid.uuid4().hex[:8]}",
            request_id=request_id or f"req_{uuid.uuid4().hex[:8]}",
            requested_language=language or self._config.voice.stt.language,
            utterance_segment_start_ms=utterance_segment_start_ms,
            vad_quality_flags=vad_quality_flags,
            vad_uncertain=vad_uncertain,
            vad_no_speech=vad_no_speech,
            preview_only=True,
            allow_temporary_wav=allow_temporary_wav,
            cancel_token=cancel_token,
            timeout_seconds=timeout_seconds,
        )
        return self.transcribe_request(req)

    def transcribe_utterance(
        self,
        utterance: UtteranceResult,
        *,
        language: str | None = None,
        allow_temporary_wav: bool | None = None,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
    ) -> TranscriptResult:
        flags = tuple(f.value for f in utterance.quality_flags)
        vad_no_speech = "NO_ACTIVITY_DETECTED" in flags or utterance.status.value == "NO_ACTIVITY"
        vad_uncertain = bool(utterance.review_required) or utterance.status.value == "UNCERTAIN"
        rate = max(1, utterance.output_format.sample_rate)
        offset_ms = int(round((utterance.segment_start_sample / float(rate)) * 1000.0))

        return self.transcribe_pcm(
            pcm_bytes=utterance.pcm_bytes,
            audio_format=utterance.output_format,
            language=language,
            capture_id=utterance.capture_id,
            utterance_id=utterance.utterance_id,
            request_id=utterance.request_id,
            utterance_segment_start_ms=offset_ms,
            vad_quality_flags=flags,
            vad_uncertain=vad_uncertain,
            vad_no_speech=vad_no_speech,
            allow_temporary_wav=allow_temporary_wav,
            cancel_token=cancel_token,
            timeout_seconds=timeout_seconds,
        )

    def transcribe_capture(
        self,
        capture: CaptureResult,
        *,
        language: str | None = None,
        allow_temporary_wav: bool | None = None,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
    ) -> TranscriptResult:
        if capture.utterance is not None and isinstance(capture.utterance, UtteranceResult):
            return self.transcribe_utterance(
                capture.utterance,
                language=language,
                allow_temporary_wav=allow_temporary_wav,
                cancel_token=cancel_token,
                timeout_seconds=timeout_seconds,
            )

        flags: list[str] = []
        if capture.overflowed:
            flags.append("INPUT_OVERFLOW")
        if not capture.success and not capture.cancelled:
            flags.append("INCOMPLETE_CAPTURE")
        fmt = capture.normalized_format or capture.native_format or TARGET_CAPTURE_FORMAT
        return self.transcribe_pcm(
            pcm_bytes=capture.pcm_bytes,
            audio_format=fmt,
            language=language,
            capture_id=capture.session_id,
            vad_quality_flags=tuple(flags),
            allow_temporary_wav=allow_temporary_wav,
            cancel_token=cancel_token,
            timeout_seconds=timeout_seconds,
        )

    def transcribe_request(self, request: RecognitionRequest) -> TranscriptResult:
        if not self._in_flight_lock.acquire(blocking=False):
            return TranscriptResult(
                transcript_id=f"tr_{uuid.uuid4().hex[:10]}",
                request_id=request.request_id or f"req_{uuid.uuid4().hex[:8]}",
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self._provider.provider_id,
                model_id=self._config.voice.stt.model_id,
                runtime_version="",
                status=TranscriptStatus.RESOURCE_BLOCKED,
                requested_language=request.requested_language,
                review_required=True,
                complete=False,
                error_code="STT_CONCURRENT_REQUEST_BLOCKED",
                message="Another offline speech recognition request is already running (max concurrent = 1).",
                preview_only=True,
            )
        try:
            deadline = time.monotonic() + float(request.timeout_seconds or self._config.voice.stt.recognition_timeout_seconds)
            res = self._provider.transcribe(request, on_state_change=self._set_state)
            if res.status in {TranscriptStatus.TRANSCRIBED, TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED} and res.raw_text.strip():
                self._provider_registry.mark_operationally_verified(res.provider_id)
            elif not res.complete:
                fb_decision = evaluate_provider_fallback(
                    config=self._config,
                    primary_result=res,
                    request=request,
                    fallback_provider=self._fallback_provider,
                    attempt_number=0,
                    deadline_monotonic=deadline,
                    command_already_executed=False,
                )
                if fb_decision.allowed and self._fallback_provider is not None:
                    fb_res = self._fallback_provider.transcribe(request, on_state_change=self._set_state)
                    conflict, conflict_msg = detect_critical_provider_conflict(res, fb_res)
                    if conflict:
                        res = TranscriptResult(
                            transcript_id=fb_res.transcript_id,
                            request_id=fb_res.request_id,
                            capture_id=fb_res.capture_id,
                            utterance_id=fb_res.utterance_id,
                            provider_id=fb_res.provider_id,
                            model_id=fb_res.model_id,
                            runtime_version=fb_res.runtime_version,
                            status=TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED,
                            raw_text=fb_res.raw_text,
                            requested_language=request.requested_language,
                            detected_language=fb_res.detected_language,
                            audio_duration_ms=fb_res.audio_duration_ms,
                            transcription_duration_ms=res.transcription_duration_ms + fb_res.transcription_duration_ms,
                            review_required=True,
                            complete=False,
                            error_code="STT_PROVIDER_CONFLICT",
                            message=conflict_msg,
                            warnings=list(fb_res.warnings) + [conflict_msg],
                        )
                    else:
                        if fb_res.status in {TranscriptStatus.TRANSCRIBED, TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED} and fb_res.raw_text.strip():
                            self._provider_registry.mark_operationally_verified(fb_res.provider_id)
                        warn = f"Fallback provider '{fb_res.provider_id}' used after '{res.provider_id}' failure ({res.error_code})."
                        res = TranscriptResult(
                            transcript_id=fb_res.transcript_id,
                            request_id=fb_res.request_id,
                            capture_id=fb_res.capture_id,
                            utterance_id=fb_res.utterance_id,
                            provider_id=fb_res.provider_id,
                            model_id=fb_res.model_id,
                            runtime_version=fb_res.runtime_version,
                            status=fb_res.status,
                            raw_text=fb_res.raw_text,
                            segments=fb_res.segments,
                            requested_language=fb_res.requested_language,
                            detected_language=fb_res.detected_language,
                            audio_duration_ms=fb_res.audio_duration_ms,
                            transcription_duration_ms=res.transcription_duration_ms + fb_res.transcription_duration_ms,
                            realtime_factor=fb_res.realtime_factor,
                            quality_flags=fb_res.quality_flags + ("FALLBACK_PROVIDER_USED",),
                            review_required=True,
                            complete=fb_res.complete,
                            preview_only=True,
                            cleanup_status=fb_res.cleanup_status,
                            error_code=fb_res.error_code,
                            warnings=list(fb_res.warnings) + [warn],
                            message=f"{fb_res.message} [{warn}]",
                        )
            safe_meta = res.to_safe_dict(include_transcript_text=False)
            with self._lock:
                self._last_result_meta = safe_meta
            # Never log raw spoken transcripts unless explicitly overridden; log_raw_transcript is locked false.
            self._logger.info(
                "STT request completed status=%s provider=%s lang=%s detected=%s duration_ms=%.1f rtf=%s cleanup=%s",
                res.status.value,
                res.provider_id,
                res.requested_language,
                res.detected_language,
                res.transcription_duration_ms,
                res.realtime_factor,
                res.cleanup_status,
            )
            return res
        finally:
            self._in_flight_lock.release()

    def cancel_active(self, *, cleanup_timeout_seconds: float = 5.0) -> bool:
        return self._provider.cancel_active(cleanup_timeout_seconds=cleanup_timeout_seconds)

    def shutdown(self) -> None:
        self._provider.shutdown()
        self.refresh_readiness(deep_hash_verify=False)

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self._config.voice.stt.enabled,
                "provider_id": self._provider.provider_id,
                "state": self._state.value,
                "available": self.is_available(),
                "model_id": self._config.voice.stt.model_id,
                "language": self._config.voice.stt.language,
                "preview_only": self._config.voice.stt.preview_only,
                "allow_temporary_wav": self._config.voice.stt.privacy.allow_temporary_wav,
                "last_result": dict(self._last_result_meta) if self._last_result_meta else None,
            }
