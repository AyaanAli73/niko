"""Speech recognition providers: Disabled, Fake (tests), and offline WhisperCppProvider."""

from __future__ import annotations

import threading
import time
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable

from jarvis_lite.brain.local_model.compatibility import check_cpu_compatibility
from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.recognition.asset_manager import load_speech_manifest, verify_stt_assets
from jarvis_lite.voice.recognition.audio_preparation import validate_and_prepare_audio
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.language_policy import validate_requested_language
from jarvis_lite.voice.recognition.models import (
    RecognitionMetrics,
    RecognitionRequest,
    SttLifecycleState,
    TranscriptResult,
    TranscriptSegment,
    TranscriptStatus,
)
from jarvis_lite.voice.recognition.process_manager import WhisperSubprocessRunner
from jarvis_lite.voice.recognition.resource_policy import acquire_stt_worker_resources
from jarvis_lite.voice.recognition.temporary_workspace import create_temp_stt_workspace
from jarvis_lite.voice.recognition.transcript_parser import parse_whisper_json_output
from jarvis_lite.voice.recognition.transcript_quality import evaluate_transcript_quality
from jarvis_lite.voice.recognition.whisper_cli import build_whisper_cli_invocation


class BaseSpeechRecognitionProvider(ABC):
    """Canonical offline speech-to-text provider interface for Part 6.3."""

    provider_id: str = "unknown"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True when runtime & model are verified and ready."""

    @abstractmethod
    def transcribe(
        self,
        request: RecognitionRequest,
        *,
        on_state_change: Callable[[SttLifecycleState], None] | None = None,
    ) -> TranscriptResult:
        """Transcribe canonical PCM audio and return a structured TranscriptResult."""

    def cancel_active(self, *, cleanup_timeout_seconds: float = 5.0) -> bool:
        return False

    def shutdown(self) -> None:
        return None


class DisabledSpeechProvider(BaseSpeechRecognitionProvider):
    """Safe default provider returned when [voice.stt].enabled = false."""

    provider_id = "disabled"

    def is_available(self) -> bool:
        return False

    def transcribe(
        self,
        request: RecognitionRequest,
        *,
        on_state_change: Callable[[SttLifecycleState], None] | None = None,
    ) -> TranscriptResult:
        if on_state_change:
            on_state_change(SttLifecycleState.DISABLED)
        return TranscriptResult(
            transcript_id=f"tr_{uuid.uuid4().hex[:10]}",
            request_id=request.request_id or f"req_{uuid.uuid4().hex[:8]}",
            capture_id=request.capture_id,
            utterance_id=request.utterance_id,
            provider_id=self.provider_id,
            model_id="",
            runtime_version="",
            status=TranscriptStatus.FAILED,
            requested_language=request.requested_language,
            review_required=True,
            complete=False,
            error_code="STT_DISABLED",
            message="Offline speech recognition is disabled in configuration ([voice.stt].enabled = false).",
        )


class FakeSpeechRecognitionProvider(BaseSpeechRecognitionProvider):
    """Deterministic unit/integration test double — never spawns whisper-cli.exe or uses physical mic."""

    provider_id = "fake_whisper_cpp"

    def __init__(
        self,
        *,
        config: JarvisConfig,
        raw_text: str = "open notepad",
        detected_language: str | None = "en",
        segments: tuple[TranscriptSegment, ...] | None = None,
        delay_seconds: float = 0.0,
        error_code: str | None = None,
        error_message: str = "",
        no_speech_prob: float | None = None,
        avg_logprob: float | None = None,
        model_id: str = "whisper_tiny_multilingual",
        runtime_version: str = "b5907-fake",
        cleanup_status: str = "cleaned",
    ) -> None:
        self._config = config
        self.raw_text = raw_text
        self.detected_language = detected_language
        self.segments = segments
        self.delay_seconds = delay_seconds
        self.error_code = error_code
        self.error_message = error_message
        self.no_speech_prob = no_speech_prob
        self.avg_logprob = avg_logprob
        self.model_id = model_id
        self.runtime_version = runtime_version
        self.cleanup_status = cleanup_status
        self.invocations: list[RecognitionRequest] = []
        self._cancel_event = threading.Event()

    def is_available(self) -> bool:
        return bool(self._config.voice.stt.enabled)

    def cancel_active(self, *, cleanup_timeout_seconds: float = 5.0) -> bool:
        self._cancel_event.set()
        return True

    def transcribe(
        self,
        request: RecognitionRequest,
        *,
        on_state_change: Callable[[SttLifecycleState], None] | None = None,
    ) -> TranscriptResult:
        self._cancel_event.clear()
        self.invocations.append(request)
        tr_id = f"tr_{uuid.uuid4().hex[:10]}"
        req_id = request.request_id or f"req_{uuid.uuid4().hex[:8]}"
        stt_cfg = self._config.voice.stt

        if on_state_change:
            on_state_change(SttLifecycleState.VALIDATING_AUDIO)

        try:
            lang = validate_requested_language(request.requested_language or stt_cfg.language)
            prepared = validate_and_prepare_audio(request, config=stt_cfg)
        except SttError as exc:
            status = (
                TranscriptStatus.CANCELLED
                if exc.code == "STT_CANCELLED"
                else TranscriptStatus.AUDIO_REJECTED
                if exc.code == "STT_AUDIO_REJECTED"
                else TranscriptStatus.FAILED
            )
            if on_state_change:
                on_state_change(
                    SttLifecycleState.CANCELLED if status == TranscriptStatus.CANCELLED else SttLifecycleState.FAILED
                )
            return TranscriptResult(
                transcript_id=tr_id,
                request_id=req_id,
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self.provider_id,
                model_id=self.model_id,
                runtime_version=self.runtime_version,
                status=status,
                requested_language=request.requested_language,
                review_required=True,
                complete=False,
                error_code=exc.code,
                message=exc.message,
                preview_only=True,
            )

        allow_tmp = (
            bool(request.allow_temporary_wav)
            if request.allow_temporary_wav is not None
            else bool(stt_cfg.privacy.allow_temporary_wav)
        )
        if not allow_tmp:
            if on_state_change:
                on_state_change(SttLifecycleState.FAILED)
            return TranscriptResult(
                transcript_id=tr_id,
                request_id=req_id,
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self.provider_id,
                model_id=self.model_id,
                runtime_version=self.runtime_version,
                status=TranscriptStatus.FAILED,
                requested_language=lang,
                audio_duration_ms=prepared.audio_duration_ms,
                review_required=True,
                complete=False,
                error_code="STT_TEMP_WAV_NOT_ALLOWED",
                message="Temporary WAV creation is disallowed ([voice.stt.privacy].allow_temporary_wav = false).",
                preview_only=True,
            )

        if self.error_code:
            if on_state_change:
                on_state_change(SttLifecycleState.FAILED)
            return TranscriptResult(
                transcript_id=tr_id,
                request_id=req_id,
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self.provider_id,
                model_id=self.model_id,
                runtime_version=self.runtime_version,
                status=TranscriptStatus.FAILED,
                requested_language=lang,
                audio_duration_ms=prepared.audio_duration_ms,
                review_required=True,
                complete=False,
                error_code=self.error_code,
                message=self.error_message or f"Simulated failure ({self.error_code}).",
                cleanup_status=self.cleanup_status,
                preview_only=True,
            )

        t0 = time.monotonic()
        if on_state_change:
            on_state_change(SttLifecycleState.TRANSCRIBING)
        if self.delay_seconds > 0.0:
            deadline = t0 + self.delay_seconds
            while time.monotonic() < deadline:
                if self._cancel_event.is_set() or is_cancel_triggered(request.cancel_token):
                    if on_state_change:
                        on_state_change(SttLifecycleState.CANCELLED)
                    return TranscriptResult(
                        transcript_id=tr_id,
                        request_id=req_id,
                        capture_id=request.capture_id,
                        utterance_id=request.utterance_id,
                        provider_id=self.provider_id,
                        model_id=self.model_id,
                        runtime_version=self.runtime_version,
                        status=TranscriptStatus.CANCELLED,
                        requested_language=lang,
                        audio_duration_ms=prepared.audio_duration_ms,
                        review_required=True,
                        complete=False,
                        error_code="STT_CANCELLED",
                        message="Speech recognition cancelled during processing.",
                        cleanup_status=self.cleanup_status,
                        preview_only=True,
                    )
                time.sleep(0.02)

        if is_cancel_triggered(request.cancel_token) or self._cancel_event.is_set():
            if on_state_change:
                on_state_change(SttLifecycleState.CANCELLED)
            return TranscriptResult(
                transcript_id=tr_id,
                request_id=req_id,
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self.provider_id,
                model_id=self.model_id,
                runtime_version=self.runtime_version,
                status=TranscriptStatus.CANCELLED,
                requested_language=lang,
                audio_duration_ms=prepared.audio_duration_ms,
                review_required=True,
                complete=False,
                error_code="STT_CANCELLED",
                message="Speech recognition cancelled.",
                cleanup_status=self.cleanup_status,
                preview_only=True,
            )

        elapsed_ms = max(1.0, (time.monotonic() - t0) * 1000.0)
        end_ms = max(1, int(round(prepared.audio_duration_ms)))
        segs = self.segments or (
            TranscriptSegment(
                segment_index=0,
                start_ms=0,
                end_ms=end_ms,
                capture_offset_start_ms=request.utterance_segment_start_ms,
                capture_offset_end_ms=request.utterance_segment_start_ms + end_ms,
                text=self.raw_text,
                no_speech_prob=self.no_speech_prob,
                avg_logprob=self.avg_logprob,
            ),
        )
        conf_avail = (self.no_speech_prob is not None) or (self.avg_logprob is not None)
        metrics = RecognitionMetrics(
            inference_ms=round(elapsed_ms, 2),
            confidence_available=conf_avail,
            mean_no_speech_prob=self.no_speech_prob,
            mean_logprob=self.avg_logprob,
        )
        qual = evaluate_transcript_quality(
            raw_text=self.raw_text,
            requested_language=lang,
            detected_language=self.detected_language,
            metrics=metrics,
            vad_quality_flags=request.vad_quality_flags,
            vad_uncertain=prepared.vad_uncertain,
        )
        if on_state_change:
            on_state_change(SttLifecycleState.COMPLETED)

        rtf = (elapsed_ms / prepared.audio_duration_ms) if prepared.audio_duration_ms > 0 else None
        return TranscriptResult(
            transcript_id=tr_id,
            request_id=req_id,
            capture_id=request.capture_id,
            utterance_id=request.utterance_id,
            provider_id=self.provider_id,
            model_id=self.model_id,
            runtime_version=self.runtime_version,
            status=qual.status,
            requested_language=lang,
            detected_language=self.detected_language,
            raw_text=self.raw_text,
            segments=segs,
            recognition_metrics=metrics,
            quality_flags=qual.flags,
            review_required=qual.review_required,
            transcription_duration_ms=round(elapsed_ms, 2),
            audio_duration_ms=prepared.audio_duration_ms,
            realtime_factor=round(rtf, 4) if rtf is not None else None,
            complete=qual.status in {TranscriptStatus.TRANSCRIBED, TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED},
            warnings=list(prepared.warnings) + list(qual.warnings),
            cleanup_status=self.cleanup_status,
            message="Fake offline speech recognition completed (preview-only).",
            preview_only=True,
        )


class WhisperCppProvider(BaseSpeechRecognitionProvider):
    """Genuine CPU-only whisper.cpp subprocess speech recognition provider."""

    provider_id = "whisper_cpp"

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        budget_manager: ResourceBudgetManager,
        qwen_service: Any = None,
        heavy_coordinator: HeavyWorkerCoordinator | None = None,
        subprocess_runner: WhisperSubprocessRunner | None = None,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._budget_manager = budget_manager
        self._qwen_service = qwen_service
        self._coordinator = heavy_coordinator
        self._runner = subprocess_runner or WhisperSubprocessRunner()

    def is_available(self) -> bool:
        stt = self._config.voice.stt
        if not stt.enabled:
            return False
        cpu_chk = check_cpu_compatibility()
        if not cpu_chk.compatible:
            return False
        try:
            rep = verify_stt_assets(config=stt, project_root=self._project_root, deep_hash_verify=False)
            return rep.verified
        except SttError:
            return False

    def cancel_active(self, *, cleanup_timeout_seconds: float = 5.0) -> bool:
        return self._runner.cancel_active(cleanup_timeout_seconds=cleanup_timeout_seconds)

    def shutdown(self) -> None:
        self.cancel_active(cleanup_timeout_seconds=3.0)

    def _error_result(
        self,
        *,
        tr_id: str,
        req_id: str,
        request: RecognitionRequest,
        model_id: str,
        runtime_version: str,
        status: TranscriptStatus,
        error_code: str,
        message: str,
        audio_duration_ms: float = 0.0,
        cleanup_status: str = "not_applicable",
        temp_remaining: tuple[str, ...] = (),
        warnings: list[str] | None = None,
    ) -> TranscriptResult:
        return TranscriptResult(
            transcript_id=tr_id,
            request_id=req_id,
            capture_id=request.capture_id,
            utterance_id=request.utterance_id,
            provider_id=self.provider_id,
            model_id=model_id,
            runtime_version=runtime_version,
            status=status,
            requested_language=request.requested_language,
            audio_duration_ms=audio_duration_ms,
            review_required=True,
            complete=False,
            warnings=warnings or [],
            error_code=error_code,
            message=message,
            cleanup_status=cleanup_status,
            temp_files_remaining=temp_remaining,
            preview_only=True,
        )

    def transcribe(
        self,
        request: RecognitionRequest,
        *,
        on_state_change: Callable[[SttLifecycleState], None] | None = None,
    ) -> TranscriptResult:
        stt = self._config.voice.stt
        tr_id = f"tr_{uuid.uuid4().hex[:10]}"
        req_id = request.request_id or f"req_{uuid.uuid4().hex[:8]}"
        t_start = time.monotonic()

        if not stt.enabled:
            if on_state_change:
                on_state_change(SttLifecycleState.DISABLED)
            return self._error_result(
                tr_id=tr_id,
                req_id=req_id,
                request=request,
                model_id=stt.model_id,
                runtime_version="",
                status=TranscriptStatus.FAILED,
                error_code="STT_DISABLED",
                message="Offline speech recognition is disabled ([voice.stt].enabled = false).",
            )

        manifest_rt_version = ""
        estimated_ram_mb = 260.0
        try:
            manifest = load_speech_manifest((self._project_root / stt.manifest_path).resolve())
            manifest_rt_version = manifest.runtime.runtime_release
            estimated_ram_mb = float(manifest.runtime.estimated_ram_mb)
        except Exception:  # noqa: BLE001
            pass

        # 1. Verify CPU compatibility and asset integrity before loading/running native worker
        cpu_chk = check_cpu_compatibility()
        if not cpu_chk.compatible:
            if on_state_change:
                on_state_change(SttLifecycleState.FAILED)
            return self._error_result(
                tr_id=tr_id,
                req_id=req_id,
                request=request,
                model_id=stt.model_id,
                runtime_version=manifest_rt_version,
                status=TranscriptStatus.FAILED,
                error_code="STT_RUNTIME_INCOMPATIBLE",
                message="; ".join(cpu_chk.issues) or "Host CPU is incompatible with whisper.cpp CPU runtime.",
            )

        try:
            ver = verify_stt_assets(config=stt, project_root=self._project_root, deep_hash_verify=True)
        except SttError as exc:
            if on_state_change:
                on_state_change(SttLifecycleState.ASSETS_MISSING)
            return self._error_result(
                tr_id=tr_id,
                req_id=req_id,
                request=request,
                model_id=stt.model_id,
                runtime_version=manifest_rt_version,
                status=TranscriptStatus.FAILED,
                error_code=exc.error_code,
                message=exc.message,
            )
        if not ver.verified or not ver.model_path or not ver.executable_path:
            if on_state_change:
                on_state_change(SttLifecycleState.ASSETS_MISSING)
            return self._error_result(
                tr_id=tr_id,
                req_id=req_id,
                request=request,
                model_id=stt.model_id,
                runtime_version=manifest_rt_version,
                status=TranscriptStatus.FAILED,
                error_code=ver.error_code or "STT_ASSETS_MISSING",
                message=ver.message,
            )

        # 2. Validate language and canonical audio payload
        if on_state_change:
            on_state_change(SttLifecycleState.VALIDATING_AUDIO)
        try:
            lang = validate_requested_language(request.requested_language or stt.language)
            prepared = validate_and_prepare_audio(request, config=stt)
        except SttError as exc:
            st = (
                TranscriptStatus.CANCELLED
                if exc.code == "STT_CANCELLED"
                else TranscriptStatus.AUDIO_REJECTED
                if exc.code == "STT_AUDIO_REJECTED"
                else TranscriptStatus.FAILED
            )
            if on_state_change:
                on_state_change(SttLifecycleState.CANCELLED if st == TranscriptStatus.CANCELLED else SttLifecycleState.FAILED)
            return self._error_result(
                tr_id=tr_id,
                req_id=req_id,
                request=request,
                model_id=stt.model_id,
                runtime_version=manifest_rt_version,
                status=st,
                error_code=exc.code,
                message=exc.message,
            )

        # 3. Enforce ResourceBudgetManager and single heavy-worker policy with Qwen
        if on_state_change:
            on_state_change(SttLifecycleState.WAITING_FOR_RESOURCES)
        reservation = None
        workspace = None
        try:
            reservation = acquire_stt_worker_resources(
                config=self._config,
                budget_manager=self._budget_manager,
                estimated_ram_mb=estimated_ram_mb,
                qwen_service=self._qwen_service,
                coordinator=self._coordinator,
            )

            if is_cancel_triggered(request.cancel_token):
                raise SttError("STT_CANCELLED", "Recognition request cancelled before temporary file creation.")

            allow_tmp = (
                bool(request.allow_temporary_wav)
                if request.allow_temporary_wav is not None
                else bool(stt.privacy.allow_temporary_wav)
            )
            workspace = create_temp_stt_workspace(
                project_root=self._project_root,
                allow_temporary_wav=allow_tmp,
            )
            temp_wav_bytes = workspace.write_canonical_wav(prepared.pcm_bytes, prepared.audio_format)

            invocation = build_whisper_cli_invocation(
                config=stt,
                executable_path=Path(ver.executable_path),
                model_path=Path(ver.model_path),
                wav_path=workspace.wav_path,
                output_prefix=workspace.output_prefix,
                language=lang,
            )

            if on_state_change:
                on_state_change(SttLifecycleState.STARTING)
            launch_wall_time = time.time()
            timeout_seconds = min(
                float(stt.max_timeout_seconds),
                float(request.timeout_seconds or stt.recognition_timeout_seconds),
            )
            if on_state_change:
                on_state_change(SttLifecycleState.TRANSCRIBING)

            sub_res = self._runner.run(
                invocation,
                timeout_seconds=timeout_seconds,
                cleanup_timeout_seconds=float(stt.cleanup_timeout_seconds),
                cancel_token=request.cancel_token,
            )

            if is_cancel_triggered(request.cancel_token):
                raise SttError("STT_CANCELLED", "Speech recognition cancelled before output finalization.")

            if on_state_change:
                on_state_change(SttLifecycleState.FINALIZING)

            parsed = parse_whisper_json_output(
                invocation.json_path,
                expected_dir=workspace.request_dir,
                launch_wall_time=launch_wall_time,
                utterance_offset_ms=request.utterance_segment_start_ms,
            )

            c_start = time.monotonic()
            cleanup_status, temp_rem = workspace.cleanup()
            cleanup_ms = (time.monotonic() - c_start) * 1000.0
            workspace = None  # already cleaned

            metrics = RecognitionMetrics(
                model_load_ms=None,  # whisper-cli combines load + decode in one short-lived process
                inference_ms=round(sub_res.duration_ms, 2),
                cleanup_ms=round(cleanup_ms, 2),
                peak_worker_rss_mb=sub_res.peak_rss_mb,
                process_cpu_percent=sub_res.cpu_percent,
                temp_wav_bytes=temp_wav_bytes,
                native_json_bytes=parsed.native_json_bytes,
                confidence_available=parsed.confidence_available,
                mean_no_speech_prob=parsed.mean_no_speech_prob,
                mean_logprob=parsed.mean_logprob,
            )
            qual = evaluate_transcript_quality(
                raw_text=parsed.raw_text,
                requested_language=lang,
                detected_language=parsed.detected_language,
                metrics=metrics,
                vad_quality_flags=request.vad_quality_flags,
                vad_uncertain=prepared.vad_uncertain,
            )
            total_ms = (time.monotonic() - t_start) * 1000.0
            rtf = (total_ms / prepared.audio_duration_ms) if prepared.audio_duration_ms > 0 else None
            warnings = list(prepared.warnings) + list(qual.warnings)
            if cleanup_status != "cleaned":
                warnings.append(f"Temporary STT workspace cleanup incomplete: {', '.join(temp_rem)}")

            if on_state_change:
                on_state_change(SttLifecycleState.COMPLETED)

            return TranscriptResult(
                transcript_id=tr_id,
                request_id=req_id,
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self.provider_id,
                model_id=stt.model_id,
                runtime_version=manifest_rt_version,
                status=qual.status,
                requested_language=lang,
                detected_language=parsed.detected_language,
                raw_text=parsed.raw_text,
                segments=parsed.segments,
                recognition_metrics=metrics,
                quality_flags=qual.flags,
                review_required=qual.review_required,
                transcription_duration_ms=round(total_ms, 2),
                audio_duration_ms=prepared.audio_duration_ms,
                realtime_factor=round(rtf, 4) if rtf is not None else None,
                complete=qual.status in {TranscriptStatus.TRANSCRIBED, TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED},
                warnings=warnings,
                cleanup_status=cleanup_status,
                temp_files_remaining=temp_rem,
                message="Offline speech recognition completed (preview-only; not executed).",
                preview_only=True,
            )
        except SttError as exc:
            cleanup_status = "not_applicable"
            temp_rem: tuple[str, ...] = ()
            if workspace is not None:
                cleanup_status, temp_rem = workspace.cleanup()
            if exc.code == "STT_CANCELLED":
                st = TranscriptStatus.CANCELLED
                if on_state_change:
                    on_state_change(SttLifecycleState.CANCELLED)
            elif exc.code == "STT_RESOURCE_BLOCKED":
                st = TranscriptStatus.RESOURCE_BLOCKED
                if on_state_change:
                    on_state_change(SttLifecycleState.FAILED)
            elif exc.code == "STT_AUDIO_REJECTED":
                st = TranscriptStatus.AUDIO_REJECTED
                if on_state_change:
                    on_state_change(SttLifecycleState.FAILED)
            else:
                st = TranscriptStatus.FAILED
                if on_state_change:
                    on_state_change(SttLifecycleState.FAILED)
            return self._error_result(
                tr_id=tr_id,
                req_id=req_id,
                request=request,
                model_id=stt.model_id,
                runtime_version=manifest_rt_version,
                status=st,
                error_code=exc.code,
                message=exc.message,
                audio_duration_ms=prepared.audio_duration_ms,
                cleanup_status=cleanup_status,
                temp_remaining=temp_rem,
            )
        except Exception as exc:  # noqa: BLE001
            cleanup_status = "not_applicable"
            temp_rem = ()
            if workspace is not None:
                cleanup_status, temp_rem = workspace.cleanup()
            if on_state_change:
                on_state_change(SttLifecycleState.FAILED)
            return self._error_result(
                tr_id=tr_id,
                req_id=req_id,
                request=request,
                model_id=stt.model_id,
                runtime_version=manifest_rt_version,
                status=TranscriptStatus.FAILED,
                error_code="STT_PROCESSING_FAILED",
                message=f"Unexpected speech recognition failure: {exc}",
                audio_duration_ms=prepared.audio_duration_ms,
                cleanup_status=cleanup_status,
                temp_remaining=temp_rem,
            )
        finally:
            if workspace is not None and not workspace.cleaned_up:
                workspace.cleanup()
            if reservation is not None:
                reservation.release()
