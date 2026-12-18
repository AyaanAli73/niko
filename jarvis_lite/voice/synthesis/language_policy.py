"""Language validation, plain-text safety checks, and bounded character limits for Part 7.1 TTS."""

from __future__ import annotations

import re

from jarvis_lite.config.schema import VoiceTtsConfig
from jarvis_lite.voice.synthesis.errors import TtsError

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_SSML_XML_RE = re.compile(r"<\s*(?:speak|voice|prosody|break|say-as|phoneme|sub|audio|\?xml)\b", re.IGNORECASE)

SUPPORTED_EN_CODES = frozenset({"en", "en-gb", "en-us", "english"})
SUPPORTED_HI_CODES = frozenset({"hi", "hi-in", "hindi"})


def contains_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI_RE.search(text or ""))


def canonicalize_tts_language(requested_language: str, text: str) -> str:
    """Resolve requested language strictly to 'en-gb', 'en-us', or 'hi-in' without silent English-over-Hindi substitution."""
    lang = (requested_language or "").strip().lower()
    if lang in {"en", "english", "en-gb"}:
        if contains_devanagari(text):
            raise TtsError(
                "TTS_LANGUAGE_UNSUPPORTED",
                "Devanagari Hindi script cannot be routed to an English TTS voice cleanly.",
            )
        return "en-gb"
    if lang == "en-us":
        if contains_devanagari(text):
            raise TtsError(
                "TTS_LANGUAGE_UNSUPPORTED",
                "Devanagari Hindi script cannot be routed to a US English TTS voice cleanly.",
            )
        return "en-us"
    if lang in SUPPORTED_HI_CODES:
        return "hi-in"
    if lang in {"hinglish", "auto", ""}:
        return "hi-in" if contains_devanagari(text) else "en-gb"
    raise TtsError(
        "TTS_LANGUAGE_UNSUPPORTED",
        f"Unsupported TTS language '{requested_language}' (expected English or Hindi).",
    )


def validate_plain_tts_text(text: str, *, config: VoiceTtsConfig) -> str:
    """Reject empty text, forbidden SSML/XML payloads, and inputs exceeding Part 7.1 bounds (no silent truncation)."""
    clean = (text or "").strip()
    if not clean:
        raise TtsError("TTS_SYNTHESIS_FAILED", "Cannot synthesize empty TTS text.")
    if not config.allow_ssml_or_xml and _SSML_XML_RE.search(clean):
        raise TtsError(
            "TTS_SYNTHESIS_FAILED",
            "SSML/XML markup injection rejected ([voice.tts].allow_ssml_or_xml = false; plain text only).",
        )
    if len(clean) > config.max_input_characters:
        raise TtsError(
            "TTS_INPUT_TOO_LONG",
            f"TTS text length {len(clean)} exceeds maximum {config.max_input_characters} characters (silent truncation disabled).",
        )
    return clean
