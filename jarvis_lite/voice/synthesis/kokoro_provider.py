"""BaseTtsProvider contract, KokoroOnnxProvider, and TextOnlyProvider (Part 7.1)."""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.synthesis.asset_manager import verify_tts_assets
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.language_policy import (
    canonicalize_tts_language,
    validate_plain_tts_text,
)
from jarvis_lite.voice.synthesis.models import (
    SpeechRequest,
    SpeechResult,
    TtsSynthesisStatus,
)
from jarvis_lite.voice.synthesis.onnx_session import (
    DirectKokoroOnnxSession,
    probe_onnxruntime_tts_dependencies,
)
from jarvis_lite.voice.synthesis.phonemizer import (
    DualFrontendPhonemizer,
    probe_phonemizer_dependencies,
)
from jarvis_lite.voice.synthesis.voice_registry import VoicePresetRegistry


class BaseTtsProvider(ABC):
    """Unified offline speech synthesis provider interface."""

    provider_id: str = "unknown"

    @abstractmethod
    def is_available(self, *, language: str | None = None) -> bool:
        """Return True when runtime dependencies, assets, and language support are verified."""

    @abstractmethod
    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        """Generate validated audio (without modifying files/devices automatically)."""

    def cancel_active(self) -> bool:
        return False

    def unload(self) -> None:
        return None


class TextOnlyProvider(BaseTtsProvider):
    """Non-audio fallback preserving plain text response safely."""

    provider_id = "text_only"

    def is_available(self, *, language: str | None = None) -> bool:
        return True

    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        return SpeechResult(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id="text_only",
            voice_id="none",
            language=request.requested_language,
            status=TtsSynthesisStatus.SYNTHESIZED,
            playback_status="text_only",
            message="Text-only response retained cleanly (no speech synthesis performed).",
        )


class KokoroOnnxProvider(BaseTtsProvider):
    """Direct CPU ONNX Kokoro-82M v1.0 synthesis provider (Python 3.14.4 safe)."""

    provider_id = "kokoro_onnx"

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        budget_manager: ResourceBudgetManager,
        preset_registry: VoicePresetRegistry | None = None,
        onnx_session: DirectKokoroOnnxSession | None = None,
        phonemizer: DualFrontendPhonemizer | None = None,
        coordinator: HeavyWorkerCoordinator | None = None,
        waveform_validator: Any = None,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._budget_manager = budget_manager
        self._coordinator = coordinator
        self._cancel_event = threading.Event()
        self._presets = preset_registry or VoicePresetRegistry(
            presets_path=(self._project_root / config.voice.tts.kokoro.presets_path).resolve()
        )
        self._session = onnx_session or DirectKokoroOnnxSession(
            config=config.voice.tts.kokoro,
            project_root=self._project_root,
        )
        self._phonemizer = phonemizer
        self._waveform_validator = waveform_validator

    def is_available(self, *, language: str | None = None) -> bool:
        if not self._config.voice.tts.enabled:
            return False
        ort_ok, ort_compat, _ = probe_onnxruntime_tts_dependencies()
        ph_ok, ph_compat, _ = probe_phonemizer_dependencies()
        if not (ort_ok and ort_compat and ph_ok and ph_compat):
            return False
        try:
            rep = verify_tts_assets(
                config=self._config.voice.tts.kokoro,
                project_root=self._project_root,
                deep_hash_verify=False,
            )
            return rep.verified
        except TtsError:
            return False

    def cancel_active(self) -> bool:
        self._cancel_event.set()
        return True

    def unload(self) -> None:
        self._session.unload()

    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        from jarvis_lite.voice.synthesis.resource_policy import acquire_tts_worker_resources
        from jarvis_lite.voice.synthesis.waveform_validation import validate_and_pack_waveform

        self._cancel_event.clear()
        t0 = time.monotonic()
        tts_cfg = self._config.voice.tts
        k_cfg = tts_cfg.kokoro

        if not tts_cfg.enabled:
            return SpeechResult(
                request_id=request.request_id,
                provider_id=self.provider_id,
                model_id="kokoro-82m-v1.0-onnx-quantized",
                voice_id=request.voice_id or "",
                language=request.requested_language,
                status=TtsSynthesisStatus.DISABLED,
                error_code="TTS_DISABLED",
                message="Offline TTS is disabled ([voice.tts].enabled = false).",
            )

        resv = None
        try:
            text = validate_plain_tts_text(request.text, config=tts_cfg)
            eff_lang = canonicalize_tts_language(request.requested_language, text)
            preset = self._presets.resolve_for_request(
                language=eff_lang,
                preset_id=request.preset_id,
                voice_id=request.voice_id,
                preferred_provider=self.provider_id,
            )

            if self._cancel_event.is_set() or is_cancel_triggered(request.cancellation_reference):
                raise TtsError("TTS_CANCELLED", "Synthesis cancelled before asset verification.")

            if k_cfg.require_asset_verification:
                rep = verify_tts_assets(
                    config=k_cfg,
                    project_root=self._project_root,
                    deep_hash_verify=False,
                )
                if not rep.verified:
                    raise TtsError("TTS_ASSETS_MISSING", "; ".join(rep.issues))

            resv = acquire_tts_worker_resources(
                config=self._config,
                budget_manager=self._budget_manager,
                owner_id=self.provider_id,
                estimated_ram_mb=280.0,
                coordinator=self._coordinator,
            )

            vocab = self._session.load_vocab()
            phon = self._phonemizer or DualFrontendPhonemizer(vocab=vocab)
            seq = phon.phonemize_and_encode(text=text, language_tag=eff_lang)

            if self._cancel_event.is_set() or is_cancel_triggered(request.cancellation_reference):
                raise TtsError("TTS_CANCELLED", "Synthesis cancelled after phonemization.")

            voice_path = (
                self._project_root / "models" / "tts" / "kokoro" / "voices" / f"{preset.voice_id}.bin"
            ).resolve()
            style_row = self._session.load_voice_style_row(
                voice_id=preset.voice_id,
                voice_bin_path=voice_path,
                phoneme_length=seq.content_token_count,
            )
            self._session.initialize()

            if self._cancel_event.is_set() or is_cancel_triggered(request.cancellation_reference):
                raise TtsError("TTS_CANCELLED", "Synthesis cancelled before ONNX inference.")

            raw_samples = self._session.run_inference(
                token_ids=seq.token_ids,
                style_vector=style_row,
                speed=float(request.speed or preset.speed or tts_cfg.speed),
            )

            if self._cancel_event.is_set() or is_cancel_triggered(request.cancellation_reference):
                raise TtsError("TTS_CANCELLED", "Obsolete synthesis waveform discarded after cancellation.")

            waveform = (
                self._waveform_validator(raw_samples, sample_rate=24000, max_seconds=tts_cfg.max_audio_seconds)
                if self._waveform_validator
                else validate_and_pack_waveform(
                    raw_samples,
                    sample_rate=24000,
                    max_seconds=float(tts_cfg.max_audio_seconds),
                )
            )
            synth_ms = (time.monotonic() - t0) * 1000.0
            return SpeechResult(
                request_id=request.request_id,
                provider_id=self.provider_id,
                model_id="kokoro-82m-v1.0-onnx-quantized",
                voice_id=preset.voice_id,
                language=eff_lang,
                status=TtsSynthesisStatus.SYNTHESIZED,
                sample_rate=waveform.sample_rate,
                channels=waveform.channels,
                audio_frame_count=waveform.frame_count,
                audio_duration_ms=waveform.duration_ms,
                synthesis_duration_ms=synth_ms,
                playback_status="synthesized_only",
                phonemizer_used=seq.frontend_name,
                phoneme_token_count=seq.content_token_count,
                waveform=waveform,
                message=f"Kokoro ONNX synthesized {waveform.duration_ms:.0f} ms audio cleanly ({preset.voice_id}).",
            )
        except TtsError as exc:
            st = (
                TtsSynthesisStatus.CANCELLED
                if exc.code == "TTS_CANCELLED"
                else (
                    TtsSynthesisStatus.ASSETS_MISSING
                    if exc.code == "TTS_ASSETS_MISSING"
                    else (
                        TtsSynthesisStatus.RESOURCE_BLOCKED
                        if exc.code == "TTS_RESOURCE_BLOCKED"
                        else (
                            TtsSynthesisStatus.INCOMPATIBLE
                            if exc.code in {"TTS_DEPENDENCY_MISSING", "TTS_PHONEMIZER_UNAVAILABLE"}
                            else TtsSynthesisStatus.FAILED
                        )
                    )
                )
            )
            return SpeechResult(
                request_id=request.request_id,
                provider_id=self.provider_id,
                model_id="kokoro-82m-v1.0-onnx-quantized",
                voice_id=request.voice_id or "",
                language=request.requested_language,
                status=st,
                synthesis_duration_ms=(time.monotonic() - t0) * 1000.0,
                error_code=exc.code,
                message=exc.message,
            )
        finally:
            if resv is not None:
                resv.release()
