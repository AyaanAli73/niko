"""Explicit language policy for Whisper Tiny Multilingual (auto, en, hi only)."""

from __future__ import annotations

from jarvis_lite.voice.recognition.errors import SttError

SUPPORTED_WHISPER_LANGUAGES = frozenset({"auto", "en", "hi"})
ALLOWED_STT_LANGUAGES = SUPPORTED_WHISPER_LANGUAGES
LANGUAGE_LABELS = {
    "auto": "Auto (Multilingual / Hinglish)",
    "en": "English",
    "hi": "Hindi",
}


def validate_requested_language(language: str | None) -> str:
    """Validate Whisper language parameter without inventing unofficial codes like 'hinglish'."""
    norm = (language or "auto").strip().lower()
    if norm not in SUPPORTED_WHISPER_LANGUAGES:
        raise SttError(
            "STT_LANGUAGE_UNSUPPORTED",
            (
                f"Unsupported Whisper language '{language}'. Use 'auto' (recommended for Hinglish/mixed speech), "
                "'en' (English), or 'hi' (Hindi)."
            ),
            remediation="Set language to 'auto', 'en', or 'hi'. Hinglish normalization occurs in Part 6.4.",
        )
    return norm
