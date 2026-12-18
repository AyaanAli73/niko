"""Unicode-aware Devanagari/Latin validation, digit conversion, and script classification."""

from __future__ import annotations

import unicodedata

from jarvis_lite.voice.normalization.models import UnicodeInspection

_DEVANAGARI_RANGE = range(0x0900, 0x0980)
_DEVANAGARI_DIGITS = frozenset("०१२३४५६७८९")
_DEVANAGARI_TRANS = str.maketrans("०१२३४५६७८९", "0123456789")
_INVISIBLE_STRIP_CHARS = frozenset({"\u200b", "\ufeff", "\u200e", "\u200f"})


def is_devanagari_char(ch: str) -> bool:
    return ord(ch) in _DEVANAGARI_RANGE


def normalize_devanagari_digits(text: str) -> str:
    return text.translate(_DEVANAGARI_TRANS)


def detect_script_of_span(text: str) -> str:
    has_lat = any("A" <= ch <= "Z" or "a" <= ch <= "z" for ch in text)
    has_dev = any(is_devanagari_char(ch) for ch in text)
    if has_lat and has_dev:
        return "mixed"
    if has_dev:
        return "devanagari"
    if has_lat:
        return "latin"
    return "neutral"


def inspect_unicode_transcript(raw_text: str) -> UnicodeInspection:
    """Apply lossless Devanagari NFC, inspect invisible/control chars, and detect scripts."""
    if not isinstance(raw_text, str):
        return UnicodeInspection(
            clean_text="",
            script_profile="unknown",
            has_latin=False,
            has_devanagari=False,
            has_unsupported_script=True,
            unsupported_chars=("non-string",),
        )

    # Preserve combining marks cleanly in NFC without blanket NFKC corruption of symbols
    nfc = unicodedata.normalize("NFC", raw_text)
    disallowed_ctl: list[str] = []
    unsupported: list[str] = []
    cleaned_chars: list[str] = []
    invisible_stripped = 0
    has_lat = False
    has_dev = False
    has_dev_digits = False

    for ch in nfc:
        cp = ord(ch)
        cat = unicodedata.category(ch)
        if cp < 0x20 or cp == 0x7F:
            if ch in {"\n", "\r", "\t"}:
                cleaned_chars.append(" ")
            else:
                disallowed_ctl.append(f"U+{cp:04X}")
            continue
        if ch in _INVISIBLE_STRIP_CHARS:
            invisible_stripped += 1
            continue
        if ch in _DEVANAGARI_DIGITS:
            has_dev_digits = True
        if is_devanagari_char(ch):
            has_dev = True
            cleaned_chars.append(ch)
            continue
        if cp < 0x0080 or cat in {"Pd", "Po", "Ps", "Pe", "Pi", "Pf", "Sc", "Zs", "Mn", "Mc"}:
            if "A" <= ch <= "Z" or "a" <= ch <= "z":
                has_lat = True
            cleaned_chars.append(ch)
            continue
        # Other non-Latin/non-Devanagari scripts (e.g., Hangul/Arabic hallucinations from Whisper)
        if cat.startswith(("L", "N")):
            unsupported.append(ch)
        cleaned_chars.append(ch)

    if has_lat and has_dev:
        profile = "mixed"
    elif has_dev:
        profile = "devanagari"
    elif has_lat:
        profile = "latin"
    else:
        profile = "unknown"

    return UnicodeInspection(
        clean_text="".join(cleaned_chars),
        script_profile=profile,
        has_latin=has_lat,
        has_devanagari=has_dev,
        has_unsupported_script=len(unsupported) > 0,
        unsupported_chars=tuple(dict.fromkeys(unsupported))[:8],
        disallowed_control_chars=tuple(dict.fromkeys(disallowed_ctl))[:8],
        invisible_chars_stripped=invisible_stripped,
        devanagari_digits_present=has_dev_digits,
    )
