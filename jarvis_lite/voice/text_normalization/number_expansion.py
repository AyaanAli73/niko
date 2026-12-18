"""Semantic number classification & deterministic EN/HI expansion preserving protected spans."""

from __future__ import annotations

import re

from jarvis_lite.voice.text_normalization.english_numbers import (
    digits_to_english_words,
    int_to_english_words,
    numeric_string_to_english,
    ordinal_to_english_words,
)
from jarvis_lite.voice.text_normalization.hindi_numbers import (
    digits_to_hindi_words,
    int_to_hindi_words,
    numeric_string_to_hindi,
    ordinal_to_hindi_words,
)
from jarvis_lite.voice.text_normalization.models import TransformationEdit
from jarvis_lite.voice.text_normalization.unicode_policy import normalize_devanagari_digits

_ORDINAL_EN_RE = re.compile(r"\b(\d+)(?:st|nd|rd|th)\b", re.IGNORECASE)
_PERCENT_RE = re.compile(r"(?<![A-Za-z0-9_])([+-]?(?:[0-9०-९]+(?:,[0-9०-९]{2,3})*)(?:\.[0-9०-९]+)?)\s*%")
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_\./])([+-]?(?:[0-9०-९]+(?:,[0-9०-९]{2,3})*)(?:\.[0-9०-९]+)?)(?!\.\d)(?![A-Za-z0-9_/:])"
)


def expand_semantic_version(version_text: str, *, lang_mode: str) -> str:
    """Expand software version preserving all numeric components (e.g., 3.14.4 -> three point fourteen point four)."""
    parts = [p for p in normalize_devanagari_digits(version_text).split(".") if p]
    if lang_mode == "hi":
        return " दशमलव ".join(int_to_hindi_words(int(p)) if p.isdigit() else p for p in parts)
    return " point ".join(int_to_english_words(int(p)) if p.isdigit() else p for p in parts)


def expand_ipv4_address(ip_text: str, *, lang_mode: str) -> str:
    """Expand IPv4 octets digit-by-digit joined by dot without treating as decimals."""
    octets = normalize_devanagari_digits(ip_text).split(".")
    if lang_mode == "hi":
        return " डॉट ".join(digits_to_hindi_words(o) for o in octets)
    return " dot ".join(digits_to_english_words(o) for o in octets)


def expand_filename_for_speech(filename_text: str, *, lang_mode: str) -> str:
    """Read filename cleanly without treating embedded years or extensions recklessly."""
    stem, dot, ext = filename_text.rpartition(".")
    if not dot:
        return filename_text
    stem_clean = stem.replace("_", " ").replace("-", " ")
    ext_upper = ext.upper()
    if lang_mode == "hi":
        return f"{stem_clean} डॉट {' '.join(ext_upper)}"
    return f"{stem_clean} dot {' '.join(ext_upper)}"


def expand_numbers(
    text: str,
    *,
    lang_mode: str,
    english_style: str = "british",
    numeric_style: str = "indian",
) -> tuple[str, list[TransformationEdit]]:
    edits: list[TransformationEdit] = []
    out = text
    is_hi = lang_mode == "hi"

    def _repl_ord(m: re.Match[str]) -> str:
        val = int(m.group(1))
        rep = ordinal_to_hindi_words(val) if is_hi else ordinal_to_english_words(val, english_style=english_style)
        edits.append(
            TransformationEdit(
                rule_id="number.ordinal",
                stage="number",
                source_span=m.span(),
                source_text=m.group(0),
                replacement_text=rep,
            )
        )
        return rep

    out = _ORDINAL_EN_RE.sub(_repl_ord, out)

    def _repl_pct(m: re.Match[str]) -> str:
        raw_num = m.group(1)
        rep = (
            numeric_string_to_hindi(raw_num, numeric_style=numeric_style, is_percentage=True)
            if is_hi
            else numeric_string_to_english(
                raw_num,
                english_style=english_style,
                numeric_style=numeric_style,
                is_percentage=True,
            )
        )
        edits.append(
            TransformationEdit(
                rule_id="number.percentage",
                stage="number",
                source_span=m.span(),
                source_text=m.group(0),
                replacement_text=rep,
            )
        )
        return rep

    out = _PERCENT_RE.sub(_repl_pct, out)

    def _repl_num(m: re.Match[str]) -> str:
        raw_num = m.group(1)
        rep = (
            numeric_string_to_hindi(raw_num, numeric_style=numeric_style, is_percentage=False)
            if is_hi
            else numeric_string_to_english(
                raw_num,
                english_style=english_style,
                numeric_style=numeric_style,
                is_percentage=False,
            )
        )
        edits.append(
            TransformationEdit(
                rule_id="number.general",
                stage="number",
                source_span=m.span(),
                source_text=m.group(0),
                replacement_text=rep,
            )
        )
        return rep

    out = _NUMBER_RE.sub(_repl_num, out)
    return out, edits
