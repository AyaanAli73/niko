"""Unified TtsProviderRegistry and fallback coordinator (Part 7.1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.synthesis.asset_manager import verify_tts_assets
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.models import TtsProviderDescriptor, TtsProviderState
from jarvis_lite.voice.synthesis.onnx_session import probe_onnxruntime_tts_dependencies
from jarvis_lite.voice.synthesis.phonemizer import probe_phonemizer_dependencies
from jarvis_lite.voice.synthesis.piper_provider import probe_piper_dependencies, verify_piper_assets
from jarvis_lite.voice.synthesis.sapi_provider import probe_sapi_availability


class TtsProviderRegistry:
    """Read-only registry inspecting Kokoro ONNX, Windows SAPI, and text-only TTS providers."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        verified_providers: set[str] | None = None,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._verified: set[str] = set(verified_providers or set())

    def mark_operationally_verified(self, provider_id: str) -> None:
        self._verified.add(provider_id)

    def _inspect_kokoro(self) -> TtsProviderDescriptor:
        tts = self._config.voice.tts
        ort_ok, ort_compat, ort_note = probe_onnxruntime_tts_dependencies()
        ph_ok, ph_compat, ph_note = probe_phonemizer_dependencies()
        deps_ok = ort_ok and ort_compat and ph_ok and ph_compat
        try:
            ver = verify_tts_assets(
                config=tts.kokoro,
                project_root=self._project_root,
                deep_hash_verify=False,
            )
            assets_present = ver.model_present and ver.config_present and len(ver.missing_voices) == 0
            assets_verified = ver.verified
        except TtsError:
            assets_present = False
            assets_verified = False

        op_ver = "kokoro_onnx" in self._verified
        if not tts.enabled:
            state = TtsProviderState.DISABLED
        elif not (ort_ok and ph_ok):
            state = TtsProviderState.DEPENDENCY_MISSING
        elif not (ort_compat and ph_compat):
            state = TtsProviderState.INCOMPATIBLE
        elif not assets_verified:
            state = TtsProviderState.ASSETS_MISSING
        elif op_ver:
            state = TtsProviderState.OPERATIONALLY_VERIFIED
        else:
            state = TtsProviderState.AVAILABLE

        return TtsProviderDescriptor(
            provider_id="kokoro_onnx",
            display_name="Kokoro-82M v1.0 ONNX Quantized (Direct CPU)",
            implemented=True,
            enabled=tts.enabled,
            state=state,
            supported_languages=("en-gb", "en-us", "hi-in"),
            dependencies_satisfied=deps_ok,
            dependency_note=f"{ort_note} | {ph_note}",
            assets_present=assets_present,
            asset_verified=assets_verified,
            operational_verified=op_ver,
            estimated_ram_mb=280.0,
            license="Apache-2.0 (model); GPL-3.0+ (optional phonemizer/espeak-ng)",
            limitations=(
                "kokoro-onnx==0.6.1 excludes Python 3.14 (<3.14); direct ONNX Runtime adapter used instead.",
            ),
        )

    def _inspect_sapi(self) -> TtsProviderDescriptor:
        tts = self._config.voice.tts
        ok, voices, note = probe_sapi_availability()
        langs: list[str] = []
        if any(v.is_english for v in voices):
            langs.append("en-us")
        if any(v.is_hindi for v in voices):
            langs.append("hi-in")

        op_ver = "windows_sapi" in self._verified
        if not tts.enabled:
            state = TtsProviderState.DISABLED
        elif not ok or not voices:
            state = TtsProviderState.INCOMPATIBLE
        elif op_ver:
            state = TtsProviderState.OPERATIONALLY_VERIFIED
        else:
            state = TtsProviderState.AVAILABLE

        lims = []
        if not any(v.is_hindi for v in voices):
            lims.append("No desktop Hindi SAPI voice installed; Hindi synthesis falls back to text.")

        return TtsProviderDescriptor(
            provider_id="windows_sapi",
            display_name="Windows SAPI Desktop Fallback (comtypes SpVoice)",
            implemented=True,
            enabled=tts.enabled,
            state=state,
            supported_languages=tuple(langs),
            dependencies_satisfied=ok,
            dependency_note=note,
            assets_present=bool(voices),
            asset_verified=bool(voices),
            operational_verified=op_ver,
            estimated_ram_mb=25.0,
            license="Windows OS built-in COM API",
            limitations=tuple(lims),
        )

    def _inspect_piper(self) -> TtsProviderDescriptor:
        tts = self._config.voice.tts
        p_cfg = tts.piper
        deps_ok, deps_compat, dep_note = probe_piper_dependencies()
        assets_ok, asset_note, info = verify_piper_assets(
            config=p_cfg,
            project_root=self._project_root,
            deep_hash=False,
        )
        lang = str(info.get("language", "")).lower().replace("_", "-")
        langs = (lang,) if lang else ("en-gb", "hi-in")
        if not tts.enabled or not p_cfg.enabled:
            state = TtsProviderState.DISABLED
        elif not deps_ok:
            state = TtsProviderState.DEPENDENCY_MISSING
        elif not deps_compat:
            state = TtsProviderState.INCOMPATIBLE
        elif not assets_ok:
            state = TtsProviderState.ASSETS_MISSING
        elif "piper" in self._verified:
            state = TtsProviderState.OPERATIONALLY_VERIFIED
        else:
            state = TtsProviderState.AVAILABLE

        return TtsProviderDescriptor(
            provider_id="piper",
            display_name="Optional Piper Neural TTS (CPU)",
            implemented=True,
            enabled=tts.enabled and p_cfg.enabled,
            state=state,
            supported_languages=langs,
            dependencies_satisfied=deps_ok and deps_compat,
            dependency_note=f"{dep_note} | {asset_note}",
            assets_present=assets_ok,
            asset_verified=assets_ok,
            operational_verified="piper" in self._verified,
            estimated_ram_mb=90.0,
            license="GPL-3.0-or-later (piper-tts); per-voice model license",
            limitations=("Optional provider; disabled by default unless explicitly approved.",),
        )

    def _inspect_text_only(self) -> TtsProviderDescriptor:
        return TtsProviderDescriptor(
            provider_id="text_only",
            display_name="Text-Only Safe Fallback",
            implemented=True,
            enabled=True,
            state=TtsProviderState.AVAILABLE,
            supported_languages=("en-gb", "en-us", "hi-in"),
            dependencies_satisfied=True,
            dependency_note="No external audio or neural dependencies required.",
            assets_present=True,
            asset_verified=True,
            operational_verified=True,
            estimated_ram_mb=0.0,
            license="Workspace license",
        )

    def list_providers(self) -> list[TtsProviderDescriptor]:
        return [self._inspect_kokoro(), self._inspect_piper(), self._inspect_sapi(), self._inspect_text_only()]

    def summary(self) -> dict[str, Any]:
        return {
            "configured_mode": self._config.voice.tts.provider,
            "primary_provider": self._config.voice.tts.primary_provider,
            "fallback_provider": self._config.voice.tts.fallback_provider,
            "providers": [p.to_dict() for p in self.list_providers()],
        }
