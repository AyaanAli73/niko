"""Stable public Speech Normalization facade (Phase 07, Part 7.2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.text_normalization import (
    CodeSwitchingStrategy,
    PhonemeValidationReport,
    ResponseStatusMetadata,
    SpeechNormalizationResult,
    SpeechNormalizer,
    SpeechPlan,
    SpeechPrivacyStatus,
    SpeechSegment,
    TextSpan,
    TransformationEdit,
)


def normalize_for_speech(
    text: str,
    *,
    config: JarvisConfig,
    project_root: Path,
    language: str = "",
    strategy: str = "",
    metadata: ResponseStatusMetadata | None = None,
    cancel_token: Any = None,
) -> SpeechNormalizationResult:
    """Convenience helper wrapping SpeechNormalizer cleanly without invoking any synthesis."""
    return SpeechNormalizer(config=config, project_root=project_root).normalize(
        text,
        language=language,
        strategy_override=strategy,
        metadata=metadata,
        cancel_token=cancel_token,
    )


__all__ = [
    "CodeSwitchingStrategy",
    "PhonemeValidationReport",
    "ResponseStatusMetadata",
    "SpeechNormalizationResult",
    "SpeechNormalizer",
    "SpeechPlan",
    "SpeechPrivacyStatus",
    "SpeechSegment",
    "TextSpan",
    "TransformationEdit",
    "normalize_for_speech",
]
