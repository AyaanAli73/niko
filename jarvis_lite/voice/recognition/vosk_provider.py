"""Optional single-language Vosk SpeechRecognitionProvider with isolated worker support."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import MIB, ResourceBudgetManager
from jarvis_lite.tools.document_control.pdf.resource_limits import WindowsJobObject
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.recognition.audio_preparation import validate_and_prepare_audio
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.models import (
    RecognitionRequest,
    SttLifecycleState,
    TranscriptResult,
    TranscriptSegment,
    TranscriptStatus,
)
from jarvis_lite.voice.recognition.provider import BaseSpeechRecognitionProvider
from jarvis_lite.voice.recognition.provider_policy import (
    VOSK_PROVIDER_LANGUAGE_MAP,
    VOSK_PROVIDER_MODEL_MAP,
    probe_vosk_dependency,
)
from jarvis_lite.voice.recognition.resource_policy import acquire_stt_worker_resources
from jarvis_lite.voice.recognition.vosk_asset_manager import (
    verify_vosk_assets,
)
from jarvis_lite.voice.recognition.vosk_worker import run_vosk_stream_transcribe


class VoskSpeechProvider(BaseSpeechRecognitionProvider):
    """Offline single-language Vosk recognizer (`vosk_hi`, `vosk_en_us`, `vosk_en_in`)."""

    def __init__(
        self,
        *,
        provider_id: str,
        config: JarvisConfig,
        project_root: Path,
        budget_manager: ResourceBudgetManager,
        qwen_service: Any = None,
        heavy_coordinator: HeavyWorkerCoordinator | None = None,
        recognizer_factory: Any = None,
    ) -> None:
        if provider_id not in VOSK_PROVIDER_LANGUAGE_MAP:
            raise ValueError(f"Unsupported Vosk provider_id '{provider_id}'.")
        self.provider_id = provider_id
        self._language_tag = VOSK_PROVIDER_LANGUAGE_MAP[provider_id]
        self._model_id = VOSK_PROVIDER_MODEL_MAP[provider_id]
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._budget_manager = budget_manager
        self._qwen_service = qwen_service
        self._coordinator = heavy_coordinator
        self._recognizer_factory = recognizer_factory
        self._cancel_event = threading.Event()
        self._proc_lock = threading.Lock()
        self._active_proc: subprocess.Popen[str] | None = None

    def is_available(self) -> bool:
        vosk_cfg = self._config.voice.vosk
        if not vosk_cfg.enabled:
            return False
        if self._recognizer_factory is None:
            installed, compat, _msg = probe_vosk_dependency()
            if not installed or not compat:
                return False
        try:
            rep = verify_vosk_assets(
                config=vosk_cfg,
                project_root=self._project_root,
                model_id=self._model_id,
                deep_hash_verify=False,
            )
            return rep.verified
        except SttError:
            return False

    def cancel_active(self, *, cleanup_timeout_seconds: float = 5.0) -> bool:
        self._cancel_event.set()
        with self._proc_lock:
            proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=max(0.5, cleanup_timeout_seconds))
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
            return True
        return False

    def _validate_language_for_provider(self, requested_language: str) -> str:
        req = (requested_language or "auto").strip().lower()
        if self.provider_id == "vosk_hi":
            if req in {"auto", "hi", "hindi"}:
                return "hi"
            raise SttError(
                "STT_LANGUAGE_UNSUPPORTED",
                "Vosk Hindi ('vosk_hi') supports Hindi ('hi') only and cannot run single-language English queries.",
            )
        # vosk_en_us / vosk_en_in
        if req in {"auto", "en", "english", "en-us", "en-in"}:
            return self._language_tag
        raise SttError(
            "STT_LANGUAGE_UNSUPPORTED",
            f"Vosk English provider ('{self.provider_id}') cannot process requested language '{req}'.",
        )

    def _run_isolated_worker(
        self,
        *,
        model_dir: Path,
        pcm_bytes: bytes,
        chunk_ms: int,
        timeout_seconds: float,
        cancel_token: Any,
    ) -> dict[str, Any]:
        payload = json.dumps(
            {
                "model_dir": str(model_dir),
                "pcm_b64": base64.b64encode(pcm_bytes).decode("ascii"),
                "sample_rate": 16000,
                "chunk_duration_ms": chunk_ms,
            }
        )
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        exe = getattr(sys, "_base_executable", sys.executable) or sys.executable
        if Path(sys.executable).name.lower().startswith("python"):
            exe = sys.executable

        job = WindowsJobObject(memory_limit_bytes=512 * MIB) if os.name == "nt" else None
        if job is not None:
            try:
                job.create_and_configure()
            except Exception:  # noqa: BLE001
                job = None
        proc = subprocess.Popen(
            [exe, "-m", "jarvis_lite.voice.recognition.vosk_worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=str(self._project_root),
            creationflags=creation_flags,
        )
        with self._proc_lock:
            self._active_proc = proc
        try:
            if job is not None and hasattr(proc, "_handle"):
                try:
                    job.assign_process_handle(int(proc._handle))
                except Exception:  # noqa: BLE001
                    pass
            if proc.stdin is not None:
                proc.stdin.write(payload)
                proc.stdin.close()
            deadline = time.monotonic() + max(1.0, float(timeout_seconds))
            while proc.poll() is None:
                if self._cancel_event.is_set() or is_cancel_triggered(cancel_token):
                    proc.kill()
                    raise SttError("STT_CANCELLED", "Vosk worker cancelled cleanly.")
                if time.monotonic() > deadline:
                    proc.kill()
                    raise SttError("STT_TIMEOUT", f"Vosk worker exceeded timeout ({timeout_seconds:.1f}s).")
                time.sleep(0.05)
            stdout_data = proc.stdout.read() if proc.stdout else ""
            stderr_data = proc.stderr.read() if proc.stderr else ""
            if not stdout_data.strip():
                raise SttError(
                    "STT_PROCESSING_FAILED",
                    f"Vosk worker produced empty output (rc={proc.returncode}): {stderr_data.strip()}",
                )
            return json.loads(stdout_data)
        finally:
            with self._proc_lock:
                if self._active_proc is proc:
                    self._active_proc = None
            if job is not None:
                job.close()

    def transcribe(
        self,
        request: RecognitionRequest,
        *,
        on_state_change: Callable[[SttLifecycleState], None] | None = None,
    ) -> TranscriptResult:
        self._cancel_event.clear()
        tr_id = f"tr_{uuid.uuid4().hex[:10]}"
        req_id = request.request_id or f"req_{uuid.uuid4().hex[:8]}"
        vosk_cfg = self._config.voice.vosk
        stt_cfg = self._config.voice.stt
        t0 = time.monotonic()

        if not vosk_cfg.enabled:
            return TranscriptResult(
                transcript_id=tr_id,
                request_id=req_id,
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self.provider_id,
                model_id=self._model_id,
                runtime_version="vosk-optional",
                status=TranscriptStatus.FAILED,
                requested_language=request.requested_language,
                review_required=True,
                complete=False,
                error_code="STT_DISABLED",
                message="Vosk speech recognition is disabled ([voice.vosk].enabled = false).",
            )

        if on_state_change:
            on_state_change(SttLifecycleState.VALIDATING_AUDIO)

        try:
            eff_lang = self._validate_language_for_provider(request.requested_language)
            prepared = validate_and_prepare_audio(request, config=stt_cfg)
            if is_cancel_triggered(request.cancel_token):
                raise SttError("STT_CANCELLED", "Vosk recognition cancelled before start.")
        except SttError as exc:
            st = (
                TranscriptStatus.CANCELLED
                if exc.code == "STT_CANCELLED"
                else TranscriptStatus.AUDIO_REJECTED
                if exc.code == "STT_AUDIO_REJECTED"
                else TranscriptStatus.FAILED
            )
            return TranscriptResult(
                transcript_id=tr_id,
                request_id=req_id,
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self.provider_id,
                model_id=self._model_id,
                runtime_version="vosk-optional",
                status=st,
                requested_language=request.requested_language,
                review_required=True,
                complete=False,
                error_code=exc.code,
                message=exc.message,
            )

        if self._recognizer_factory is None:
            installed, compat, dep_msg = probe_vosk_dependency()
            if not installed or not compat:
                return TranscriptResult(
                    transcript_id=tr_id,
                    request_id=req_id,
                    capture_id=request.capture_id,
                    utterance_id=request.utterance_id,
                    provider_id=self.provider_id,
                    model_id=self._model_id,
                    runtime_version="vosk-optional",
                    status=TranscriptStatus.FAILED,
                    requested_language=eff_lang,
                    review_required=True,
                    complete=False,
                    error_code="STT_DEPENDENCY_MISSING" if not installed else "STT_RUNTIME_INCOMPATIBLE",
                    message=dep_msg,
                )

        try:
            ver = verify_vosk_assets(
                config=vosk_cfg,
                project_root=self._project_root,
                model_id=self._model_id,
                deep_hash_verify=False,
            )
            if not ver.verified:
                raise SttError("STT_ASSETS_MISSING", "; ".join(ver.issues))
            model_dir = Path(ver.model_dir)
        except SttError as exc:
            return TranscriptResult(
                transcript_id=tr_id,
                request_id=req_id,
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self.provider_id,
                model_id=self._model_id,
                runtime_version="vosk-optional",
                status=TranscriptStatus.FAILED,
                requested_language=eff_lang,
                review_required=True,
                complete=False,
                error_code=exc.code,
                message=exc.message,
            )

        resv = None
        try:
            resv = acquire_stt_worker_resources(
                config=self._config,
                budget_manager=self._budget_manager,
                owner_id=self.provider_id,
                estimated_ram_mb=140.0,
                qwen_service=self._qwen_service,
                coordinator=self._coordinator,
            )
            if on_state_change:
                on_state_change(SttLifecycleState.TRANSCRIBING)
            timeout_s = float(request.timeout_seconds or vosk_cfg.recognition_timeout_seconds)
            if vosk_cfg.isolate_worker_process and self._recognizer_factory is None:
                worker_out = self._run_isolated_worker(
                    model_dir=model_dir,
                    pcm_bytes=prepared.pcm_bytes,
                    chunk_ms=vosk_cfg.chunk_duration_ms,
                    timeout_seconds=timeout_s,
                    cancel_token=request.cancel_token,
                )
            else:
                worker_out = run_vosk_stream_transcribe(
                    model_dir=model_dir,
                    pcm_bytes=prepared.pcm_bytes,
                    sample_rate=16000,
                    chunk_duration_ms=vosk_cfg.chunk_duration_ms,
                    recognizer_factory=self._recognizer_factory,
                )
            if not worker_out.get("ok"):
                raise SttError(
                    str(worker_out.get("error_code", "STT_PROCESSING_FAILED")),
                    str(worker_out.get("message", "Vosk transcription failed.")),
                )
        except SttError as exc:
            st = (
                TranscriptStatus.CANCELLED
                if exc.code == "STT_CANCELLED"
                else TranscriptStatus.RESOURCE_BLOCKED
                if exc.code == "STT_RESOURCE_BLOCKED"
                else TranscriptStatus.FAILED
            )
            return TranscriptResult(
                transcript_id=tr_id,
                request_id=req_id,
                capture_id=request.capture_id,
                utterance_id=request.utterance_id,
                provider_id=self.provider_id,
                model_id=self._model_id,
                runtime_version="vosk-optional",
                status=st,
                requested_language=eff_lang,
                audio_duration_ms=prepared.duration_ms,
                review_required=True,
                complete=False,
                error_code=exc.code,
                message=exc.message,
            )
        finally:
            if resv is not None:
                resv.release()

        raw_text = str(worker_out.get("text", "")).strip()
        partial_preview = str(worker_out.get("partial_preview", "")).strip()
        raw_segs = worker_out.get("segments") or []
        segs = tuple(
            TranscriptSegment(
                segment_index=idx,
                start_ms=int(s.get("start_ms", 0)),
                end_ms=int(s.get("end_ms", 0)),
                capture_offset_start_ms=int(request.utterance_segment_start_ms) + int(s.get("start_ms", 0)),
                capture_offset_end_ms=int(request.utterance_segment_start_ms) + int(s.get("end_ms", 0)),
                text=str(s.get("text", "")),
                avg_logprob=s.get("confidence"),
            )
            for idx, s in enumerate(raw_segs)
            if str(s.get("text", "")).strip()
        )
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        rtf = (elapsed_ms / max(1.0, float(prepared.duration_ms))) if prepared.duration_ms > 0 else 0.0
        status = TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED if raw_text else TranscriptStatus.EMPTY_TRANSCRIPT
        if raw_text and not request.vad_uncertain:
            status = TranscriptStatus.TRANSCRIBED

        qflags: list[str] = ["VOSK_SINGLE_LANGUAGE_MODEL", "CONFIDENCE_NOT_CALIBRATED"]
        if partial_preview and vosk_cfg.expose_partial_transcripts:
            qflags.append("PARTIAL_PREVIEW_NON_EXECUTABLE")

        if on_state_change:
            on_state_change(SttLifecycleState.READY)

        return TranscriptResult(
            transcript_id=tr_id,
            request_id=req_id,
            capture_id=request.capture_id,
            utterance_id=request.utterance_id,
            provider_id=self.provider_id,
            model_id=self._model_id,
            runtime_version="vosk-0.3.45",
            status=status,
            raw_text=raw_text,
            segments=segs,
            requested_language=eff_lang,
            detected_language=eff_lang,
            audio_duration_ms=prepared.duration_ms,
            transcription_duration_ms=elapsed_ms,
            realtime_factor=rtf,
            quality_flags=tuple(qflags),
            review_required=True,
            complete=bool(raw_text),
            preview_only=True,
            cleanup_status="no_wav_created",
            warnings=[
                "Single-language Vosk model; Hinglish code-switching is not guaranteed."
            ],
            message="Vosk offline recognition completed (preview-only; review required).",
        )
