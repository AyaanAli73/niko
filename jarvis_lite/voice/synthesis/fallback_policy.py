"""Deterministic language-aware TTS fallback policy (Part 7.5)."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.synthesis.provider_qualification import (
    ProviderQualificationRecord,
    QualificationState,
)


@dataclass(frozen=True)
class FallbackDecision:
    selected_provider: str
    fallback_chain: tuple[str, ...]
    language_compatible: bool
    reason: str
    text_only_fallback: bool = False


class FallbackPolicyCoordinator:
    """Selects language-compatible local TTS providers without silent language substitution."""

    def __init__(self, *, config: JarvisConfig) -> None:
        self._config = config

    def _supports_language(self, rec: ProviderQualificationRecord, lang: str) -> bool:
        norm = (lang or "en").lower().replace("_", "-")
        base = norm.split("-")[0]
        if base in {"en", "hi"}:
            return any(lang_code.lower().startswith(base) for lang_code in rec.supported_languages)
        # Hinglish requires either explicit hinglish or both en & hi
        if norm == "hinglish":
            has_en = any(lang_code.lower().startswith("en") for lang_code in rec.supported_languages)
            has_hi = any(lang_code.lower().startswith("hi") for lang_code in rec.supported_languages)
            return has_en and has_hi
        return False

    def _is_eligible(self, rec: ProviderQualificationRecord) -> bool:
        if rec.qualification_status in {
            QualificationState.DISABLED,
            QualificationState.INCOMPATIBLE,
            QualificationState.FAILED,
            QualificationState.RESOURCE_BLOCKED,
        }:
            return False
        if not self._config.voice.tts.qualification.allow_unqualified_automatic_provider:
            return rec.dependency_status in {"SATISFIED", "BUILTIN"} and rec.asset_integrity_status in {
                "VERIFIED",
                "OS_DESKTOP_VOICES",
                "BUILTIN",
            }
        return True

    def select_provider(
        self,
        *,
        requested_language: str,
        records: dict[str, ProviderQualificationRecord],
        partial_playback_started: bool = False,
    ) -> FallbackDecision:
        fb = self._config.voice.tts.fallback
        if partial_playback_started and not fb.allow_replay_after_partial_playback:
            return FallbackDecision(
                selected_provider="text_only",
                fallback_chain=("text_only",),
                language_compatible=True,
                reason="Partial playback already started; replay on fallback provider forbidden.",
                text_only_fallback=True,
            )

        pref = self._config.voice.tts.provider
        order: list[str] = []
        if pref in {"kokoro_onnx", "piper", "windows_sapi", "text_only"}:
            order.append(pref)
        else:
            order.extend([self._config.voice.tts.primary_provider, "piper", self._config.voice.tts.fallback_provider])

        eligible_chain: list[str] = []
        for pid in order:
            rec = records.get(pid)
            if rec is None or pid in eligible_chain:
                continue
            if not self._is_eligible(rec):
                continue
            if fb.require_language_compatibility and not self._supports_language(rec, requested_language):
                continue
            eligible_chain.append(pid)

        if fb.text_only_if_unavailable and "text_only" not in eligible_chain:
            eligible_chain.append("text_only")

        if not eligible_chain:
            return FallbackDecision(
                selected_provider="text_only",
                fallback_chain=("text_only",),
                language_compatible=False,
                reason=f"No language-compatible local audio provider available for '{requested_language}'.",
                text_only_fallback=True,
            )

        chosen = eligible_chain[0]
        return FallbackDecision(
            selected_provider=chosen,
            fallback_chain=tuple(eligible_chain),
            language_compatible=True,
            reason=f"Selected '{chosen}' for '{requested_language}' via deterministic fallback policy.",
            text_only_fallback=(chosen == "text_only"),
        )
