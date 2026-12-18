"""Public Voice Personality facade integrating ResponseService with SpeechSynthesisService."""

from __future__ import annotations

from jarvis_lite.responses import (
    SPEECH_SPEED_PRESETS,
    PersonalityPreset,
    PersonalityRegistry,
    ResponseContext,
    ResponseKind,
    ResponseMessage,
    ResponseService,
    map_kokoro_speed_to_sapi_rate,
    resolve_speech_speed,
)

__all__ = [
    "SPEECH_SPEED_PRESETS",
    "PersonalityPreset",
    "PersonalityRegistry",
    "ResponseContext",
    "ResponseKind",
    "ResponseMessage",
    "ResponseService",
    "map_kokoro_speed_to_sapi_rate",
    "resolve_speech_speed",
]
