"""Public Text-to-Speech facade & SpeechSynthesisService orchestrating Kokoro ONNX, SAPI, & playback."""

from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import Future
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.logging_setup import LOGGER_NAMESPACE
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.cache import SpeechCacheManager
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.normalizer import ResponseStatusMetadata, SpeechNormalizer, SpeechPlan
from jarvis_lite.voice.playback import (
    AsyncSpeechScheduler,
    MicrophoneCoordinator,
    SpeechPlaybackResult,
    SpeechPriority,
)
from jarvis_lite.voice.speaker import SpeakerController
from jarvis_lite.voice.synthesis import (
    BaseTtsProvider,
    KokoroOnnxProvider,
    SpeechRequest,
    SpeechResult,
    TextOnlyProvider,
    TtsError,
    TtsProviderRegistry,
    TtsSynthesisStatus,
    VoicePresetRegistry,
    WindowsSapiProvider,
    collect_tts_diagnostics,
    export_tts_wav,
)
from jarvis_lite.voice.synthesis.waveform_validation import concat_pcm16_segments


class SpeechSynthesisService:
    """Single-flight offline speech synthesis service with pre-playback fallback & cancellation."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        budget_manager: ResourceBudgetManager,
        kokoro_provider: BaseTtsProvider | None = None,
        sapi_provider: BaseTtsProvider | None = None,
        speaker: SpeakerController | None = None,
        heavy_coordinator: HeavyWorkerCoordinator | None = None,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._budget_manager = budget_manager
        self._coordinator = heavy_coordinator
        self._logger = logging.getLogger(LOGGER_NAMESPACE)
        self._lock = threading.RLock()
        self._in_flight_lock = threading.Lock()
        self._presets = VoicePresetRegistry(
            presets_path=(self._project_root / config.voice.tts.kokoro.presets_path).resolve()
        )
        self._kokoro: BaseTtsProvider = kokoro_provider or KokoroOnnxProvider(
            config=config,
            project_root=self._project_root,
            budget_manager=budget_manager,
            preset_registry=self._presets,
            coordinator=heavy_coordinator,
        )
        self._sapi: BaseTtsProvider = sapi_provider or WindowsSapiProvider(config=config)
        self._text_only = TextOnlyProvider()
        self._speaker = speaker or SpeakerController(config=config)
        self._registry = TtsProviderRegistry(config=config, project_root=self._project_root)
        self._normalizer = SpeechNormalizer(
            config=config,
            project_root=self._project_root,
            preset_registry=self._presets,
        )
        self._cache = SpeechCacheManager(config=config.voice.tts.cache, project_root=self._project_root)
        self._mic_coordinator = MicrophoneCoordinator(config=config.voice.audio_coordination)
        self._scheduler = AsyncSpeechScheduler(
            config=config,
            synthesizer_fn=lambda req: self.synthesize_and_maybe_play(req),
            speaker=self._speaker,
            cache=self._cache,
            mic_coordinator=self._mic_coordinator,
            config_fingerprint_fn=self._normalizer.config_fingerprint,
            cancel_provider_fn=self._cancel_providers_only,
        )

    @property
    def normalizer(self) -> SpeechNormalizer:
        return self._normalizer

    @property
    def speaker(self) -> SpeakerController:
        return self._speaker

    @property
    def presets(self) -> VoicePresetRegistry:
        return self._presets

    @property
    def cache(self) -> SpeechCacheManager:
        return self._cache

    @property
    def scheduler(self) -> AsyncSpeechScheduler:
        return self._scheduler

    @property
    def mic_coordinator(self) -> MicrophoneCoordinator:
        return self._mic_coordinator

    def attach_audio_controllers(self, *, wake_controller: Any = None, capture_manager: Any = None) -> None:
        if wake_controller is not None:
            self._speaker.attach_wake_controller(wake_controller)
        if capture_manager is not None:
            self._speaker.attach_capture_manager(capture_manager)
        self._mic_coordinator.attach(wake_controller=wake_controller, capture_manager=capture_manager)

    def _cancel_providers_only(self) -> bool:
        c1 = self._kokoro.cancel_active()
        c2 = self._sapi.cancel_active()
        return bool(c1 or c2)

    def cancel_active(self) -> bool:
        c1 = self._kokoro.cancel_active()
        c2 = self._sapi.cancel_active()
        c3 = self._speaker.stop_playback()
        return bool(c1 or c2 or c3)

    def stop_speaking(self, *, reason: str = "user_stop") -> dict[str, Any]:
        return self._scheduler.stop_speaking(reason=reason)

    def unload_models(self) -> None:
        self._kokoro.unload()

    def shutdown(self) -> None:
        self._scheduler.shutdown()
        self.cancel_active()
        self.unload_models()

    def _synthesize_single_request(self, request: SpeechRequest, *, mode: str) -> SpeechResult:
        tts_cfg = self._config.voice.tts
        if mode == "text_only":
            return self._text_only.synthesize(request)
        if mode == "windows_sapi":
            return self._sapi.synthesize(request)
        if mode == "kokoro_onnx":
            return self._kokoro.synthesize(request)

        # Auto mode: prefer Kokoro if available; else pre-playback fallback to SAPI if eligible, else text_only
        if self._kokoro.is_available(language=request.requested_language):
            res = self._kokoro.synthesize(request)
        else:
            res = SpeechResult(
                request_id=request.request_id,
                provider_id="kokoro_onnx",
                model_id="kokoro-82m-v1.0-onnx-quantized",
                voice_id="",
                language=request.requested_language,
                status=TtsSynthesisStatus.ASSETS_MISSING,
                error_code="TTS_ASSETS_MISSING",
                message="Kokoro ONNX assets or dependencies unavailable; trying fallback.",
            )

        if res.status not in {TtsSynthesisStatus.SYNTHESIZED, TtsSynthesisStatus.CANCELLED}:
            if tts_cfg.fallback_provider == "windows_sapi":
                sapi_res = self._sapi.synthesize(request)
                if sapi_res.status == TtsSynthesisStatus.SYNTHESIZED:
                    self._registry.mark_operationally_verified("windows_sapi")
                    return SpeechResult(
                        **{
                            **{k: getattr(sapi_res, k) for k in sapi_res.__dataclass_fields__},
                            "fallback_used": True,
                            "warnings": sapi_res.warnings + (f"Kokoro unavailable ({res.error_code}); used Windows SAPI fallback.",),
                        }
                    )
                txt_res = self._text_only.synthesize(request)
                return SpeechResult(
                    **{
                        **{k: getattr(txt_res, k) for k in txt_res.__dataclass_fields__},
                        "fallback_used": True,
                        "error_code": sapi_res.error_code,
                        "warnings": (
                            f"Kokoro unavailable ({res.error_code}); SAPI unavailable ({sapi_res.error_code}); retained text.",
                        ),
                        "message": f"Text-only fallback: {sapi_res.message}",
                    }
                )
        return res

    def _execute_speech_plan(self, *, plan: SpeechPlan, orig_req: SpeechRequest, mode: str) -> SpeechResult:
        if plan.is_stale(current_config_fingerprint=self._normalizer.config_fingerprint()):
            return SpeechResult(
                request_id=orig_req.request_id,
                provider_id=mode,
                model_id="",
                voice_id="",
                language=orig_req.requested_language,
                status=TtsSynthesisStatus.CANCELLED,
                error_code="TTS_CANCELLED",
                message="Obsolete SpeechPlan rejected after configuration or cancellation change.",
            )
        segs = plan.segments
        if len(segs) == 1:
            s0 = segs[0]
            seg_req = SpeechRequest(
                request_id=orig_req.request_id,
                text=s0.normalized_text,
                requested_language=s0.language,
                voice_id=orig_req.voice_id or s0.voice_id,
                preset_id=orig_req.preset_id or s0.preset_id,
                speed=orig_req.speed,
                deadline_monotonic=orig_req.deadline_monotonic,
                cancellation_reference=orig_req.cancellation_reference,
                playback_requested=False,
                explicit_wav_export_path=None,
                skip_normalization=True,
            )
            res = self._synthesize_single_request(seg_req, mode=mode)
            return SpeechResult(
                **{
                    **{k: getattr(res, k) for k in res.__dataclass_fields__},
                    "normalized_applied": True,
                    "normalization_strategy": plan.selected_strategy.value,
                    "segment_count": 1,
                    "warnings": tuple(dict.fromkeys(res.warnings + plan.warnings)),
                }
            )

        # Multi-segment sequential synthesis (bounded by max_segments)
        tts_cfg = self._config.voice.tts
        seg_waveforms: list[tuple[Any, int]] = []
        total_synth_ms = 0.0
        total_tokens = 0
        used_voices: list[str] = []
        used_frontends: list[str] = []
        warnings = list(plan.warnings)
        any_fallback = False
        first_provider = ""

        for idx, seg in enumerate(segs):
            if is_cancel_triggered(orig_req.cancellation_reference):
                return SpeechResult(
                    request_id=orig_req.request_id,
                    provider_id=first_provider or mode,
                    model_id="",
                    voice_id=",".join(used_voices),
                    language=orig_req.requested_language,
                    status=TtsSynthesisStatus.CANCELLED,
                    error_code="TTS_CANCELLED",
                    message="Multi-segment synthesis cancelled cleanly.",
                )
            seg_req = SpeechRequest(
                request_id=f"{orig_req.request_id}_{idx}",
                text=seg.normalized_text,
                requested_language=seg.language,
                voice_id=seg.voice_id,
                preset_id=seg.preset_id,
                speed=orig_req.speed,
                deadline_monotonic=orig_req.deadline_monotonic,
                cancellation_reference=orig_req.cancellation_reference,
                playback_requested=False,
                explicit_wav_export_path=None,
                skip_normalization=True,
            )
            seg_res = self._synthesize_single_request(seg_req, mode=mode)
            any_fallback = any_fallback or seg_res.fallback_used
            total_synth_ms += seg_res.synthesis_duration_ms
            total_tokens += seg_res.phoneme_token_count
            warnings.extend(seg_res.warnings)
            if not first_provider:
                first_provider = seg_res.provider_id
            if seg_res.voice_id and seg_res.voice_id not in used_voices:
                used_voices.append(seg_res.voice_id)
            if seg_res.phonemizer_used and seg_res.phonemizer_used not in used_frontends:
                used_frontends.append(seg_res.phonemizer_used)

            if seg_res.status == TtsSynthesisStatus.CANCELLED:
                return seg_res
            if seg_res.waveform is None:
                # Never play partial or English-over-Hindi segments; return text-only / error honestly
                return SpeechResult(
                    request_id=orig_req.request_id,
                    provider_id=seg_res.provider_id,
                    model_id=seg_res.model_id,
                    voice_id=",".join(used_voices),
                    language=orig_req.requested_language,
                    status=seg_res.status,
                    synthesis_duration_ms=total_synth_ms,
                    phonemizer_used=",".join(used_frontends),
                    phoneme_token_count=total_tokens,
                    warnings=tuple(dict.fromkeys(warnings)),
                    error_code=seg_res.error_code,
                    message=seg_res.message,
                    fallback_used=any_fallback,
                    normalized_applied=True,
                    normalization_strategy=plan.selected_strategy.value,
                    segment_count=len(segs),
                )
            seg_waveforms.append((seg_res.waveform, seg.pause_after_ms))

        stitched = concat_pcm16_segments(seg_waveforms, max_seconds=float(tts_cfg.max_audio_seconds))
        return SpeechResult(
            request_id=orig_req.request_id,
            provider_id=first_provider or "kokoro_onnx",
            model_id="kokoro-82m-v1.0-onnx-quantized",
            voice_id=",".join(used_voices),
            language="hinglish",
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=stitched.sample_rate,
            channels=stitched.channels,
            audio_frame_count=stitched.frame_count,
            audio_duration_ms=stitched.duration_ms,
            synthesis_duration_ms=total_synth_ms,
            playback_status="synthesized_only",
            phonemizer_used=",".join(used_frontends),
            phoneme_token_count=total_tokens,
            warnings=tuple(dict.fromkeys(warnings)),
            message=f"Synthesized {len(segs)} language segments ({stitched.duration_ms:.0f} ms).",
            fallback_used=any_fallback,
            normalized_applied=True,
            normalization_strategy=plan.selected_strategy.value,
            segment_count=len(segs),
            waveform=stitched,
        )

    def synthesize_and_maybe_play(self, request: SpeechRequest) -> SpeechResult:
        tts_cfg = self._config.voice.tts
        if not tts_cfg.enabled:
            return SpeechResult(
                request_id=request.request_id,
                provider_id="disabled",
                model_id="",
                voice_id="",
                language=request.requested_language,
                status=TtsSynthesisStatus.DISABLED,
                playback_status="disabled",
                error_code="TTS_DISABLED",
                message="Offline TTS is disabled ([voice.tts].enabled = false).",
            )

        if not self._in_flight_lock.acquire(blocking=False):
            return SpeechResult(
                request_id=request.request_id,
                provider_id=tts_cfg.provider,
                model_id="",
                voice_id=request.voice_id,
                language=request.requested_language,
                status=TtsSynthesisStatus.RESOURCE_BLOCKED,
                error_code="TTS_RESOURCE_BLOCKED",
                message="Another speech synthesis request is currently running (max_concurrent_requests = 1).",
            )

        try:
            mode = (tts_cfg.provider or "auto").strip().lower()
            if tts_cfg.normalization.enabled and not request.skip_normalization:
                try:
                    eff_prov = mode if mode != "auto" else (tts_cfg.primary_provider or "kokoro_onnx")
                    plan = self._normalizer.build_speech_plan(
                        request.text,
                        request_id=request.request_id,
                        language=request.requested_language,
                        strategy_override=request.strategy_override,
                        provider_id=eff_prov,
                        voice_id=request.voice_id,
                        metadata=request.response_metadata if isinstance(request.response_metadata, ResponseStatusMetadata) else None,
                        validate_phonemes=False,
                        cancel_token=request.cancellation_reference,
                    )
                    res = self._execute_speech_plan(plan=plan, orig_req=request, mode=mode)
                except TtsError as exc:
                    st = TtsSynthesisStatus.CANCELLED if exc.code == "TTS_CANCELLED" else TtsSynthesisStatus.FAILED
                    res = SpeechResult(
                        request_id=request.request_id,
                        provider_id=mode,
                        model_id="",
                        voice_id=request.voice_id,
                        language=request.requested_language,
                        status=st,
                        error_code=exc.code,
                        message=exc.message,
                        normalized_applied=True,
                    )
            else:
                res = self._synthesize_single_request(request, mode=mode)
            fallback_used = res.fallback_used

            # Optional explicit WAV export (never auto-persists!)
            if request.explicit_wav_export_path and res.waveform is not None:
                try:
                    export_tts_wav(
                        res.waveform,
                        export_dir=(self._project_root / tts_cfg.playback.export_directory).resolve(),
                        filename=request.explicit_wav_export_path,
                        allow_export=tts_cfg.playback.allow_explicit_wav_export,
                    )
                except TtsError as exc:
                    return SpeechResult(
                        **{
                            **{k: getattr(res, k) for k in res.__dataclass_fields__},
                            "error_code": exc.code,
                            "warnings": res.warnings + (exc.message,),
                        }
                    )

            # Optional playback ONLY when explicitly requested & synthesized cleanly
            if request.playback_requested and res.waveform is not None:
                try:
                    play_status, play_ms = self._speaker.play_waveform(
                        res.waveform,
                        cancel_token=request.cancellation_reference,
                    )
                    final_st = (
                        TtsSynthesisStatus.CANCELLED
                        if play_status == "cancelled"
                        else TtsSynthesisStatus.PLAYBACK_COMPLETED
                    )
                    res = SpeechResult(
                        **{
                            **{k: getattr(res, k) for k in res.__dataclass_fields__},
                            "status": final_st,
                            "playback_duration_ms": play_ms,
                            "playback_status": play_status,
                            "fallback_used": fallback_used or res.fallback_used,
                        }
                    )
                except TtsError as exc:
                    res = SpeechResult(
                        **{
                            **{k: getattr(res, k) for k in res.__dataclass_fields__},
                            "status": TtsSynthesisStatus.FAILED,
                            "playback_status": "failed",
                            "error_code": exc.code,
                            "message": f"Synthesized audio, but playback failed: {exc.message}",
                        }
                    )

            # Never log raw speech text!
            self._logger.info(
                "TTS request completed status=%s provider=%s lang=%s audio_ms=%.1f synth_ms=%.1f playback=%s",
                res.status.value,
                res.provider_id,
                res.language,
                res.audio_duration_ms,
                res.synthesis_duration_ms,
                res.playback_status,
            )
            return res
        finally:
            self._in_flight_lock.release()

    def speak_text(
        self,
        text: str,
        *,
        language: str = "en",
        voice_id: str = "",
        preset_id: str = "",
        speed: float = 1.0,
        play: bool = False,
        cancel_token: Any = None,
        explicit_wav_export_path: str | None = None,
        strategy: str = "",
        metadata: ResponseStatusMetadata | None = None,
        skip_normalization: bool = False,
    ) -> SpeechResult:
        req = SpeechRequest(
            request_id=f"tts_{uuid.uuid4().hex[:10]}",
            text=text,
            requested_language=language,
            voice_id=voice_id,
            preset_id=preset_id,
            speed=speed,
            cancellation_reference=cancel_token,
            playback_requested=play,
            explicit_wav_export_path=explicit_wav_export_path,
            strategy_override=strategy,
            response_metadata=metadata,
            skip_normalization=skip_normalization,
        )
        return self.synthesize_and_maybe_play(req)

    def speak_async(
        self,
        text: str,
        *,
        request_id: str = "",
        response_id: str = "",
        session_id: str = "",
        response_kind: str = "VERIFIED_SUCCESS",
        language: str = "en-gb",
        personality_id: str = "classic_jarvis",
        voice_preset_id: str = "",
        voice_id: str = "",
        speed: float = 1.0,
        priority: SpeechPriority = SpeechPriority.FINAL_RESULT,
        expires_at: str | None = None,
        privacy_classification: str = "CLEAR",
        cancel_token: Any = None,
        allow_cache: bool = True,
        play: bool = True,
    ) -> Future[SpeechPlaybackResult]:
        return self._scheduler.submit_text(
            text=text,
            request_id=request_id,
            response_id=response_id,
            session_id=session_id,
            response_kind=response_kind,
            language=language,
            personality_id=personality_id,
            voice_preset_id=voice_preset_id,
            voice_id=voice_id,
            provider_preference=self._config.voice.tts.provider,
            speed=speed,
            priority=priority,
            expires_at=expires_at,
            privacy_classification=privacy_classification,
            cancel_token=cancel_token,
            allow_cache=allow_cache,
            play_audio=play,
        )

    def get_status(self) -> dict[str, Any]:
        return collect_tts_diagnostics(
            config=self._config,
            project_root=self._project_root,
            deep_hash_verify=False,
        )


__all__ = [
    "SpeakerController",
    "SpeechRequest",
    "SpeechResult",
    "SpeechSynthesisService",
]
