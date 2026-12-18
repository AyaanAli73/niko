"""Optional CPU-only Piper neural TTS provider (requires explicit approval & verified assets)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import time
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig, VoiceTtsPiperConfig
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.kokoro_provider import BaseTtsProvider
from jarvis_lite.voice.synthesis.models import (
    SpeechRequest,
    SpeechResult,
    SpeechWaveform,
    TtsSynthesisStatus,
)
from jarvis_lite.voice.synthesis.waveform_validation import validate_pcm16_waveform


def probe_piper_dependencies() -> tuple[bool, bool, str]:
    """Check whether optional piper-tts / piper package is installed without importing heavy libs."""
    for mod in ("piper", "piper_tts"):
        spec = importlib.util.find_spec(mod)
        if spec is not None:
            return True, True, f"Optional Piper module '{mod}' detected (CPU-only)."
    return False, True, "Optional piper-tts==1.9.2 not installed (disabled by default)."


def verify_piper_assets(
    *,
    config: VoiceTtsPiperConfig,
    project_root: Path,
    deep_hash: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    """Verify explicit local Piper ONNX model & matching JSON config inside project workspace."""
    if not config.model_path or not config.configuration_path:
        return False, "Piper model_path or configuration_path not configured.", {}
    root = Path(project_root).resolve()
    m_path = Path(config.model_path)
    if not m_path.is_absolute():
        m_path = (root / m_path).resolve()
    c_path = Path(config.configuration_path)
    if not c_path.is_absolute():
        c_path = (root / c_path).resolve()
    if not m_path.is_relative_to(root) or not c_path.is_relative_to(root):
        return False, "Piper assets must reside inside project workspace.", {}
    if not m_path.is_file() or not c_path.is_file():
        return False, "Piper ONNX model or JSON configuration file missing.", {}

    try:
        meta = json.loads(c_path.read_text(encoding="utf-8"))
        sr = int(meta.get("audio", {}).get("sample_rate", 0))
        if sr <= 0:
            return False, "Piper config JSON lacks valid audio.sample_rate.", {}
    except Exception as exc:  # noqa: BLE001
        return False, f"Invalid Piper config JSON: {exc}", {}

    info: dict[str, Any] = {
        "model_path": str(m_path),
        "configuration_path": str(c_path),
        "sample_rate": sr,
        "language": str(meta.get("language", {}).get("code", "")),
    }
    if deep_hash:
        info["model_sha256"] = hashlib.sha256(m_path.read_bytes()).hexdigest()
        info["config_sha256"] = hashlib.sha256(c_path.read_bytes()).hexdigest()
    return True, "Piper local assets verified.", info


class PiperSpeechProvider(BaseTtsProvider):
    """Optional CPU-only Piper TTS adapter; disabled unless explicitly configured & verified."""

    provider_id = "piper"

    def __init__(self, *, config: JarvisConfig, project_root: Path) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._voice_obj: Any = None
        self._sample_rate: int = 22050
        self._voice_lang: str = ""

    def is_available(self) -> bool:
        p_cfg = self._config.voice.tts.piper
        if not self._config.voice.tts.enabled or not p_cfg.enabled or p_cfg.use_gpu:
            return False
        deps_ok, _, _ = probe_piper_dependencies()
        if not deps_ok:
            return False
        assets_ok, _, _ = verify_piper_assets(config=p_cfg, project_root=self._project_root, deep_hash=False)
        return assets_ok

    def unload(self) -> None:
        self._voice_obj = None

    def _ensure_loaded(self) -> None:
        p_cfg = self._config.voice.tts.piper
        if not self._config.voice.tts.enabled or not p_cfg.enabled:
            raise TtsError("TTS_DISABLED", "Optional Piper provider is disabled in configuration.")
        if p_cfg.use_gpu:
            raise TtsError("TTS_SECURITY_VIOLATION", "Piper GPU inference is forbidden.")
        deps_ok, _, dep_note = probe_piper_dependencies()
        if not deps_ok:
            raise TtsError("TTS_DEPENDENCY_MISSING", dep_note)
        ok, msg, info = verify_piper_assets(config=p_cfg, project_root=self._project_root, deep_hash=False)
        if not ok:
            raise TtsError("TTS_ASSETS_MISSING", msg)
        if self._voice_obj is not None:
            return
        try:
            from piper.voice import PiperVoice  # type: ignore[import-not-found]
        except Exception as exc:  # noqa: BLE001
            raise TtsError("TTS_DEPENDENCY_MISSING", f"Unable to import piper.voice.PiperVoice: {exc}") from exc
        self._voice_obj = PiperVoice.load(
            info["model_path"],
            config_path=info["configuration_path"],
            use_cuda=False,
        )
        self._sample_rate = int(info.get("sample_rate", 22050))
        self._voice_lang = str(info.get("language", "")).lower().replace("_", "-")

    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        t0 = time.perf_counter()
        self._ensure_loaded()
        req_lang = (request.requested_language or "en-gb").lower().replace("_", "-")
        if self._voice_lang and req_lang.split("-")[0] != self._voice_lang.split("-")[0]:
            raise TtsError(
                "TTS_LANGUAGE_INCOMPATIBLE",
                f"Piper voice language '{self._voice_lang}' does not match '{req_lang}'.",
            )
        text = (request.text or "").strip()
        if not text:
            raise TtsError("TTS_EMPTY_INPUT", "Speech input text is empty.")
        if len(text) > self._config.voice.tts.max_input_characters:
            raise TtsError("TTS_INPUT_TOO_LONG", "Speech input exceeds max_input_characters.")

        pcm_chunks: list[bytes] = []
        for audio_chunk in self._voice_obj.synthesize(text):
            raw = getattr(audio_chunk, "audio_int16_bytes", None)
            if isinstance(raw, (bytes, bytearray)):
                pcm_chunks.append(bytes(raw))
        pcm_bytes = b"".join(pcm_chunks)
        wf: SpeechWaveform = validate_pcm16_waveform(
            pcm16_bytes=pcm_bytes,
            sample_rate=self._sample_rate,
            channels=1,
            max_audio_seconds=self._config.voice.tts.max_audio_seconds,
        )
        synth_ms = (time.perf_counter() - t0) * 1000.0
        return SpeechResult(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=Path(self._config.voice.tts.piper.model_path).stem or "piper",
            voice_id=request.voice_id or Path(self._config.voice.tts.piper.model_path).stem,
            language=req_lang,
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=wf.sample_rate,
            channels=wf.channels,
            audio_frame_count=wf.frame_count,
            audio_duration_ms=wf.duration_ms,
            synthesis_duration_ms=round(synth_ms, 2),
            waveform=wf,
        )
