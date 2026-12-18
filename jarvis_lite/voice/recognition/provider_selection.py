"""Safe explicit speech provider selection controller (no silent language/engine substitution)."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.provider import (
    BaseSpeechRecognitionProvider,
    DisabledSpeechProvider,
    WhisperCppProvider,
)
from jarvis_lite.voice.recognition.provider_policy import (
    REGISTERED_PROVIDER_IDS,
    ProviderDescriptor,
    ProviderReadinessState,
)
from jarvis_lite.voice.recognition.provider_registry import SpeechProviderRegistry
from jarvis_lite.voice.recognition.vosk_provider import VoskSpeechProvider


@dataclass(frozen=True)
class ProviderSelectionResult:
    selected_provider_id: str
    previous_provider_id: str
    effective_language: str
    descriptor: ProviderDescriptor
    message: str


class ProviderSelectionController:
    """Builds and safely switches between verified STT providers."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        budget_manager: ResourceBudgetManager,
        registry: SpeechProviderRegistry | None = None,
        qwen_service: Any = None,
        heavy_coordinator: HeavyWorkerCoordinator | None = None,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._budget_manager = budget_manager
        self._registry = registry or SpeechProviderRegistry(config=config, project_root=self._project_root)
        self._qwen_service = qwen_service
        self._coordinator = heavy_coordinator
        self._lock = threading.RLock()
        self._active_provider_id = config.voice.providers.default or "whisper_cpp"

    @property
    def active_provider_id(self) -> str:
        with self._lock:
            return self._active_provider_id

    @property
    def registry(self) -> SpeechProviderRegistry:
        return self._registry

    def build_provider(
        self,
        provider_id: str,
        *,
        allow_disabled: bool = False,
    ) -> BaseSpeechRecognitionProvider:
        pid = provider_id.strip().lower()
        if pid not in REGISTERED_PROVIDER_IDS:
            raise SttError("STT_PROVIDER_UNSUPPORTED", f"Unsupported STT provider '{provider_id}'.")

        desc = self._registry.get_descriptor(pid)
        if not desc.enabled:
            if allow_disabled:
                return DisabledSpeechProvider()
            raise SttError("STT_DISABLED", f"Provider '{pid}' is disabled in configuration.")

        if desc.state in {
            ProviderReadinessState.DEPENDENCY_MISSING,
            ProviderReadinessState.INCOMPATIBLE,
            ProviderReadinessState.ASSETS_MISSING,
        }:
            raise SttError(
                "STT_ASSETS_MISSING" if desc.state == ProviderReadinessState.ASSETS_MISSING else "STT_DEPENDENCY_MISSING",
                f"Provider '{pid}' is {desc.state.value}: {desc.dependency_note}",
            )

        if pid == "whisper_cpp":
            return WhisperCppProvider(
                config=self._config,
                project_root=self._project_root,
                budget_manager=self._budget_manager,
                qwen_service=self._qwen_service,
                heavy_coordinator=self._coordinator,
            )

        return VoskSpeechProvider(
            provider_id=pid,
            config=self._config,
            project_root=self._project_root,
            budget_manager=self._budget_manager,
            qwen_service=self._qwen_service,
            heavy_coordinator=self._coordinator,
        )

    def select_provider(
        self,
        *,
        provider_id: str,
        current_provider: BaseSpeechRecognitionProvider,
        requested_language: str | None = None,
        recognition_active: bool = False,
        explicit_approval: bool = True,
    ) -> tuple[BaseSpeechRecognitionProvider, ProviderSelectionResult]:
        if self._config.voice.providers.require_explicit_provider_approval and not explicit_approval:
            raise SttError(
                "STT_PROVIDER_SWITCH_DENIED",
                "Explicit user approval is required before switching speech recognition providers.",
            )
        if recognition_active:
            raise SttError(
                "STT_CONCURRENT_REQUEST_BLOCKED",
                "Cannot switch speech recognition provider while recognition is active; cancel first.",
            )

        pid = provider_id.strip().lower()
        desc = self._registry.get_descriptor(pid)
        new_provider = self.build_provider(pid, allow_disabled=False)

        eff_lang = (requested_language or "").strip().lower()
        if not eff_lang:
            eff_lang = "auto" if pid == "whisper_cpp" else desc.supported_languages[0]
        elif pid != "whisper_cpp":
            allowed = set(desc.supported_languages) | ({"en"} if any(x.startswith("en") for x in desc.supported_languages) else set())
            if eff_lang == "auto":
                eff_lang = desc.supported_languages[0]
            elif eff_lang not in allowed:
                raise SttError(
                    "STT_LANGUAGE_UNSUPPORTED",
                    f"Provider '{pid}' supports {desc.supported_languages}, not '{eff_lang}'.",
                )

        prev_id = current_provider.provider_id
        current_provider.shutdown()
        with self._lock:
            self._active_provider_id = pid

        return new_provider, ProviderSelectionResult(
            selected_provider_id=pid,
            previous_provider_id=prev_id,
            effective_language=eff_lang,
            descriptor=desc,
            message=f"Switched speech provider from '{prev_id}' to '{pid}' (lang={eff_lang}).",
        )
