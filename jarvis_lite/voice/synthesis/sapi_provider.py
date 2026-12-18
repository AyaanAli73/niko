"""Lightweight offline Windows SAPI SpVoice desktop fallback via installed comtypes."""

from __future__ import annotations

import importlib.util
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.kokoro_provider import BaseTtsProvider
from jarvis_lite.voice.synthesis.language_policy import (
    canonicalize_tts_language,
    validate_plain_tts_text,
)
from jarvis_lite.voice.synthesis.models import SpeechRequest, SpeechResult, TtsSynthesisStatus
from jarvis_lite.voice.synthesis.waveform_validation import validate_pcm16_waveform

_SAFT_22K_16BIT_MONO = 22
_SVSF_IS_NOT_XML = 8
_HINDI_LCIDS = frozenset({"439", "0439", "hi", "hi-in"})
_ENGLISH_LCIDS = frozenset({"409", "0409", "809", "0809", "1009", "c09", "en", "en-us", "en-gb"})


@dataclass(frozen=True)
class SapiVoiceInfo:
    voice_id: str
    description: str
    language_lcid: str
    gender: str
    is_english: bool
    is_hindi: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def probe_sapi_availability() -> tuple[bool, list[SapiVoiceInfo], str]:
    """Enumerate installed Windows SAPI desktop voice tokens without speaking or modifying registry."""
    if importlib.util.find_spec("comtypes") is None:
        return False, [], "comtypes package is not installed."
    try:
        import comtypes  # type: ignore[import-untyped]
        import comtypes.client  # type: ignore[import-untyped]

        comtypes.CoInitialize()
        try:
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            tokens = voice.GetVoices()
            out: list[SapiVoiceInfo] = []
            for idx in range(tokens.Count):
                tok = tokens.Item(idx)
                desc = str(tok.GetDescription())
                lcid = str(tok.GetAttribute("Language") or "").strip().lower()
                gender = str(tok.GetAttribute("Gender") or "").strip()
                out.append(
                    SapiVoiceInfo(
                        voice_id=str(tok.Id),
                        description=desc,
                        language_lcid=lcid,
                        gender=gender,
                        is_english=(lcid in _ENGLISH_LCIDS or "english" in desc.lower()),
                        is_hindi=(lcid in _HINDI_LCIDS or "hindi" in desc.lower()),
                    )
                )
            return True, out, f"Enumerated {len(out)} desktop SAPI voice token(s)."
        finally:
            comtypes.CoUninitialize()
    except Exception as exc:  # noqa: BLE001
        return False, [], f"Windows SAPI enumeration failed: {exc}"


class WindowsSapiProvider(BaseTtsProvider):
    """Offline Windows SAPI desktop fallback synthesizing strictly plain text into memory streams."""

    provider_id = "windows_sapi"

    def __init__(
        self,
        *,
        config: JarvisConfig,
        voice_enumerator: Any = None,
        synthesizer_fn: Any = None,
    ) -> None:
        self._config = config
        self._voice_enumerator = voice_enumerator or probe_sapi_availability
        self._synthesizer_fn = synthesizer_fn
        self._cancel_event = threading.Event()
        self._active_spvoice: Any = None
        self._lock = threading.Lock()

    def enumerate_voices(self) -> list[SapiVoiceInfo]:
        ok, voices, _ = self._voice_enumerator()
        return voices if ok else []

    def is_available(self, *, language: str | None = None) -> bool:
        if not self._config.voice.tts.enabled:
            return False
        ok, voices, _ = self._voice_enumerator()
        if not ok or not voices:
            return False
        if language is None:
            return True
        low = language.strip().lower()
        if low.startswith("hi"):
            return any(v.is_hindi for v in voices)
        return any(v.is_english for v in voices)

    def cancel_active(self) -> bool:
        self._cancel_event.set()
        with self._lock:
            sp = self._active_spvoice
        if sp is not None:
            try:
                # SVSFPurgeBeforeSpeak (2) + SVSFlagsAsync (1) halts JARVIS-owned SAPI voice cleanly
                sp.Speak("", 3)
            except Exception:  # noqa: BLE001
                pass
            return True
        return False

    def _select_voice(self, voices: list[SapiVoiceInfo], eff_lang: str, requested_voice: str) -> SapiVoiceInfo:
        if requested_voice and not requested_voice.startswith(("bm_", "hm_", "am_", "af_", "hf_")):
            for v in voices:
                if requested_voice.lower() in (v.description.lower(), v.voice_id.lower()):
                    if eff_lang.startswith("hi") and not v.is_hindi:
                        raise TtsError("TTS_VOICE_MISMATCH", f"Requested SAPI voice '{v.description}' does not support Hindi.")
                    return v

        if eff_lang.startswith("hi"):
            hi_voices = [v for v in voices if v.is_hindi]
            if not hi_voices:
                raise TtsError(
                    "TTS_HINDI_SAPI_UNAVAILABLE",
                    "No Hindi desktop SAPI voice is installed on Windows; refusing to speak Hindi with an English voice.",
                )
            return hi_voices[0]

        en_voices = [v for v in voices if v.is_english]
        if not en_voices:
            raise TtsError("TTS_SAPI_UNAVAILABLE", "No English desktop SAPI voice token found.")
        return en_voices[0]

    def _synthesize_to_memory(self, text: str, selected: SapiVoiceInfo, speed: float) -> tuple[bytes, int]:
        if self._synthesizer_fn is not None:
            return self._synthesizer_fn(text, selected, speed)

        result_box: dict[str, Any] = {}
        err_box: dict[str, BaseException] = {}

        def _com_worker() -> None:
            import comtypes  # type: ignore[import-untyped]
            import comtypes.client  # type: ignore[import-untyped]

            comtypes.CoInitialize()
            voice = None
            mem = None
            fmt = None
            try:
                fmt = comtypes.client.CreateObject("SAPI.SpAudioFormat")
                fmt.Type = _SAFT_22K_16BIT_MONO
                mem = comtypes.client.CreateObject("SAPI.SpMemoryStream")
                mem.Format = fmt

                voice = comtypes.client.CreateObject("SAPI.SpVoice")
                tokens = voice.GetVoices()
                for idx in range(tokens.Count):
                    tok = tokens.Item(idx)
                    if str(tok.Id) == selected.voice_id:
                        voice.Voice = tok
                        break
                rate = max(-10, min(10, int(round((float(speed) - 1.0) * 10.0))))
                voice.Rate = rate
                voice.Volume = max(0, min(100, int(round(self._config.voice.volume * 100))))
                voice.AudioOutputStream = mem

                with self._lock:
                    self._active_spvoice = voice
                try:
                    voice.Speak(text, _SVSF_IS_NOT_XML)
                finally:
                    with self._lock:
                        if self._active_spvoice is voice:
                            self._active_spvoice = None
                result_box["data"] = bytes(mem.GetData())
            except BaseException as exc:  # noqa: BLE001
                err_box["err"] = exc
            finally:
                try:
                    if voice is not None:
                        voice.AudioOutputStream = None
                except Exception:  # noqa: BLE001
                    pass
                voice = None
                mem = None
                fmt = None
                comtypes.CoUninitialize()

        t = threading.Thread(target=_com_worker, name="jarvis-sapi-com", daemon=True)
        t.start()
        t.join(timeout=max(5.0, float(self._config.voice.tts.max_audio_seconds) + 5.0))
        if "err" in err_box:
            raise TtsError("TTS_SAPI_UNAVAILABLE", f"Windows SAPI synthesis failed: {err_box['err']}")
        if "data" not in result_box:
            raise TtsError("TTS_SAPI_UNAVAILABLE", "Windows SAPI worker timed out before returning audio.")
        return result_box["data"], 22050

    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        self._cancel_event.clear()
        t0 = time.monotonic()
        tts_cfg = self._config.voice.tts
        if not tts_cfg.enabled:
            return SpeechResult(
                request_id=request.request_id,
                provider_id=self.provider_id,
                model_id="windows_sapi_desktop",
                voice_id="",
                language=request.requested_language,
                status=TtsSynthesisStatus.DISABLED,
                error_code="TTS_DISABLED",
                message="Offline TTS is disabled ([voice.tts].enabled = false).",
            )

        try:
            text = validate_plain_tts_text(request.text, config=tts_cfg)
            eff_lang = canonicalize_tts_language(request.requested_language, text)
            if self._cancel_event.is_set() or is_cancel_triggered(request.cancellation_reference):
                raise TtsError("TTS_CANCELLED", "Windows SAPI synthesis cancelled before start.")

            ok, voices, note = self._voice_enumerator()
            if not ok or not voices:
                raise TtsError("TTS_SAPI_UNAVAILABLE", note)

            selected = self._select_voice(voices, eff_lang, request.voice_id)
            pcm_bytes, sr = self._synthesize_to_memory(
                text, selected, float(request.speed or tts_cfg.speed)
            )
            if self._cancel_event.is_set() or is_cancel_triggered(request.cancellation_reference):
                raise TtsError("TTS_CANCELLED", "Obsolete Windows SAPI waveform discarded on cancellation.")

            waveform = validate_pcm16_waveform(
                pcm_bytes,
                sample_rate=sr,
                channels=1,
                max_seconds=float(tts_cfg.max_audio_seconds),
            )
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            return SpeechResult(
                request_id=request.request_id,
                provider_id=self.provider_id,
                model_id="windows_sapi_desktop",
                voice_id=selected.description,
                language=eff_lang,
                status=TtsSynthesisStatus.SYNTHESIZED,
                sample_rate=waveform.sample_rate,
                channels=waveform.channels,
                audio_frame_count=waveform.frame_count,
                audio_duration_ms=waveform.duration_ms,
                synthesis_duration_ms=elapsed_ms,
                playback_status="synthesized_only",
                phonemizer_used="windows_sapi_native",
                waveform=waveform,
                message=f"Windows SAPI synthesized {waveform.duration_ms:.0f} ms audio ({selected.description}).",
            )
        except TtsError as exc:
            st = (
                TtsSynthesisStatus.CANCELLED
                if exc.code == "TTS_CANCELLED"
                else (
                    TtsSynthesisStatus.INCOMPATIBLE
                    if exc.code in {"TTS_HINDI_SAPI_UNAVAILABLE", "TTS_SAPI_UNAVAILABLE"}
                    else TtsSynthesisStatus.FAILED
                )
            )
            return SpeechResult(
                request_id=request.request_id,
                provider_id=self.provider_id,
                model_id="windows_sapi_desktop",
                voice_id=request.voice_id or "",
                language=request.requested_language,
                status=st,
                synthesis_duration_ms=(time.monotonic() - t0) * 1000.0,
                error_code=exc.code,
                message=exc.message,
            )
