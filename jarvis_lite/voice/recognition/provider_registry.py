"""Unified SpeechProviderRegistry reporting honest availability & verification states."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.compatibility import check_cpu_compatibility
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.recognition.asset_manager import verify_stt_assets
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.provider_policy import (
    VOSK_PROVIDER_LANGUAGE_MAP,
    VOSK_PROVIDER_MODEL_MAP,
    ProviderDescriptor,
    ProviderReadinessState,
    probe_vosk_dependency,
)
from jarvis_lite.voice.recognition.vosk_asset_manager import verify_vosk_assets


class SpeechProviderRegistry:
    """Read-only registry inspecting Whisper and optional Vosk speech providers without auto-downloading."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        verified_providers: set[str] | None = None,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._verified_providers: set[str] = set(verified_providers or set())

    def mark_operationally_verified(self, provider_id: str) -> None:
        self._verified_providers.add(provider_id)

    def update_config(self, config: JarvisConfig) -> None:
        self._config = config

    def _inspect_whisper(self) -> ProviderDescriptor:
        stt = self._config.voice.stt
        cpu_chk = check_cpu_compatibility()
        cpu_ok = bool(cpu_chk.compatible)
        try:
            rep = verify_stt_assets(
                config=stt,
                project_root=self._project_root,
                deep_hash_verify=False,
            )
            assets_present = bool(rep.model_verified and rep.runtime_verified)
            assets_verified = bool(rep.verified)
        except SttError:
            assets_present = False
            assets_verified = False

        op_ver = "whisper_cpp" in self._verified_providers
        if not stt.enabled:
            state = ProviderReadinessState.DISABLED
        elif not cpu_ok:
            state = ProviderReadinessState.INCOMPATIBLE
        elif not assets_verified:
            state = ProviderReadinessState.ASSETS_MISSING
        elif op_ver:
            state = ProviderReadinessState.OPERATIONALLY_VERIFIED
        else:
            state = ProviderReadinessState.AVAILABLE

        return ProviderDescriptor(
            provider_id="whisper_cpp",
            display_name="Whisper Tiny Multilingual (whisper.cpp CPU)",
            implemented=True,
            enabled=stt.enabled,
            state=state,
            supported_languages=("auto", "en", "hi"),
            supports_multilingual_hinglish=True,
            supports_partial_results=False,
            dependencies_satisfied=cpu_ok,
            dependency_note="Standalone CPU whisper-cli.exe" if cpu_ok else "Incompatible CPU capabilities",
            assets_present=assets_present,
            asset_verified=assets_verified,
            operational_verified=op_ver,
            estimated_ram_mb=260.0,
            model_id=stt.model_id,
            license="MIT",
            limitations=(),
        )

    def _inspect_vosk(self, provider_id: str) -> ProviderDescriptor:
        vosk_cfg = self._config.voice.vosk
        lang = VOSK_PROVIDER_LANGUAGE_MAP[provider_id]
        model_id = VOSK_PROVIDER_MODEL_MAP[provider_id]
        installed, compat, dep_note = probe_vosk_dependency()
        try:
            rep = verify_vosk_assets(
                config=vosk_cfg,
                project_root=self._project_root,
                model_id=model_id,
                deep_hash_verify=False,
            )
            assets_present = rep.assets_present
            assets_verified = rep.verified
        except SttError:
            assets_present = False
            assets_verified = False

        op_ver = provider_id in self._verified_providers
        if not vosk_cfg.enabled:
            state = ProviderReadinessState.DISABLED
        elif not installed:
            state = ProviderReadinessState.DEPENDENCY_MISSING
        elif not compat:
            state = ProviderReadinessState.INCOMPATIBLE
        elif not assets_verified:
            state = ProviderReadinessState.ASSETS_MISSING
        elif op_ver:
            state = ProviderReadinessState.OPERATIONALLY_VERIFIED
        else:
            state = ProviderReadinessState.AVAILABLE

        return ProviderDescriptor(
            provider_id=provider_id,
            display_name=f"Vosk Optional Small ({lang})",
            implemented=True,
            enabled=vosk_cfg.enabled,
            state=state,
            supported_languages=(lang,),
            supports_multilingual_hinglish=False,
            supports_partial_results=vosk_cfg.expose_partial_transcripts,
            dependencies_satisfied=installed and compat,
            dependency_note=dep_note,
            assets_present=assets_present,
            asset_verified=assets_verified,
            operational_verified=op_ver,
            estimated_ram_mb=140.0,
            model_id=model_id,
            license="Apache-2.0",
            limitations=(
                "Single-language model only; does not handle multilingual Hinglish code-switching.",
            ),
        )

    def get_descriptor(self, provider_id: str) -> ProviderDescriptor:
        pid = provider_id.strip().lower()
        if pid == "whisper_cpp":
            return self._inspect_whisper()
        if pid in VOSK_PROVIDER_LANGUAGE_MAP:
            return self._inspect_vosk(pid)
        raise SttError("STT_PROVIDER_UNSUPPORTED", f"Unknown speech provider '{provider_id}'.")

    def list_providers(self) -> list[ProviderDescriptor]:
        return [
            self._inspect_whisper(),
            self._inspect_vosk("vosk_hi"),
            self._inspect_vosk("vosk_en_us"),
            self._inspect_vosk("vosk_en_in"),
        ]

    def summary(self) -> dict[str, Any]:
        descs = self.list_providers()
        return {
            "default_provider": self._config.voice.providers.default,
            "selection_mode": self._config.voice.providers.selection_mode,
            "automatic_fallback": self._config.voice.providers.automatic_fallback,
            "providers": [d.to_dict() for d in descs],
        }
