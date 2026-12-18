"""Lightweight script and lexicon-cue language classification for speech normalization."""

from __future__ import annotations

import re

from jarvis_lite.voice.text_normalization.models import (
    CodeSwitchingStrategy,
    ResponseStatusMetadata,
)
from jarvis_lite.voice.text_normalization.unicode_policy import contains_devanagari

_ROMAN_HI_STRONG_CUES = frozenset(
    {
        "hai", "hain", "hoon", "hun", "nahi", "nahin", "kya", "aap", "aapki", "aapka", "aapke",
        "gaya", "gayi", "khul", "band", "kar", "karo", "diya", "bhej", "hua", "hui", "namaste",
        "kripya", "dhanyawad", "dobara", "bataiye", "batayein", "tayyar", "taiyar", "ruk", "jaiye",
        "lekin", "abhi", "mujhe", "mein", "chalis", "chaalis", "pachas", "paya", "khol", "kholo",
        "madad", "thoda", "samajh",
    }
)
_EN_STRONG_CUES = frozenset(
    {
        "the", "is", "are", "was", "were", "have", "has", "been", "your", "this", "that", "with",
        "from", "please", "could", "would", "should", "can", "cannot", "action", "requested",
        "verified", "available", "installed", "processed", "files", "successfully", "failed",
        "confirmation", "required", "memory", "volume", "ready", "version", "open", "completed",
    }
)
_WORD_RE = re.compile(r"[A-Za-z]+")


def is_hindi_clause(text: str) -> bool:
    if contains_devanagari(text):
        return True
    words = {w.lower() for w in _WORD_RE.findall(text or "")}
    hi_hits = len(words & _ROMAN_HI_STRONG_CUES)
    return hi_hits >= 1 and (hi_hits >= len(words & _EN_STRONG_CUES))


def detect_response_language(
    text: str,
    *,
    configured_language: str = "hinglish",
    metadata: ResponseStatusMetadata | None = None,
) -> tuple[str, list[str]]:
    """Return conservative detected language ('hi-in', 'en-gb', 'en-us', 'hinglish') + cues."""
    cues: list[str] = []
    if metadata and metadata.response_language:
        ml = metadata.response_language.strip().lower()
        if ml in {"hi", "hi-in", "hindi"}:
            return "hi-in", ["trusted_metadata:hi"]
        if ml in {"en", "en-gb"}:
            return "en-gb", ["trusted_metadata:en-gb"]
        if ml == "en-us":
            return "en-us", ["trusted_metadata:en-us"]

    has_dev = contains_devanagari(text)
    words = [w.lower() for w in _WORD_RE.findall(text or "")]
    word_set = set(words)
    hi_hits = sorted(word_set & _ROMAN_HI_STRONG_CUES)
    en_hits = sorted(word_set & _EN_STRONG_CUES)
    if has_dev:
        cues.append("script:devanagari")
    if hi_hits:
        cues.append(f"roman_hi_cues:{','.join(hi_hits[:4])}")
    if en_hits:
        cues.append(f"en_cues:{','.join(en_hits[:4])}")

    pref = (configured_language or "hinglish").strip().lower()
    if pref in {"hi", "hi-in", "hindi"}:
        return "hi-in", cues or ["configured:hi"]
    if pref == "en-us":
        return ("hinglish" if has_dev else "en-us"), cues or ["configured:en-us"]
    if pref in {"en", "en-gb", "english"}:
        return ("hinglish" if has_dev else "en-gb"), cues or ["configured:en-gb"]

    # hinglish / auto detection
    if has_dev and not en_hits:
        return "hi-in", cues
    if has_dev and (en_hits or len(words) > 0):
        return "hinglish", cues
    if hi_hits and en_hits:
        return "hinglish", cues
    if hi_hits:
        return "hinglish", cues
    if en_hits:
        return "en-gb", cues
    return ("hinglish" if pref == "hinglish" else "en-gb"), cues or ["fallback:configured"]


def resolve_code_switching_strategy(
    *,
    configured_strategy: str,
    detected_language: str,
    allow_experimental_mixed: bool,
    allow_segmentation: bool,
) -> CodeSwitchingStrategy:
    raw = (configured_strategy or "hindi_dominant").strip().lower()
    if detected_language in {"en-gb", "en-us"}:
        return CodeSwitchingStrategy.ENGLISH_DOMINANT
    if detected_language == "hi-in" and raw == "english_dominant":
        return CodeSwitchingStrategy.HINDI_DOMINANT
    if raw == "mixed_phonemes":
        return CodeSwitchingStrategy.MIXED_PHONEMES if allow_experimental_mixed else CodeSwitchingStrategy.HINDI_DOMINANT
    if raw == "segmented":
        return CodeSwitchingStrategy.SEGMENTED if allow_segmentation else CodeSwitchingStrategy.HINDI_DOMINANT
    if raw == "english_dominant":
        return CodeSwitchingStrategy.ENGLISH_DOMINANT
    return CodeSwitchingStrategy.HINDI_DOMINANT
