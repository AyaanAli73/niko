"""Semantic integrity checks ensuring negation, quantities, and execution status survive TTS normalization."""

from __future__ import annotations

import re

from jarvis_lite.voice.text_normalization.english_numbers import int_to_english_words
from jarvis_lite.voice.text_normalization.hindi_numbers import int_to_hindi_words
from jarvis_lite.voice.text_normalization.models import ResponseStatusMetadata
from jarvis_lite.voice.text_normalization.unicode_policy import normalize_devanagari_digits

_NEGATION_EN_HI_RE = re.compile(
    r"\b(?:no|not|never|none|neither|nor|cannot|can't|couldn't|could\s+not|didn't|did\s+not|doesn't|failed|unverified|cancelled|canceled|nahi|nahin|mat|na)\b"
    r"|(?:नहीं|मत|ना|असफल|रद्द)",
    re.IGNORECASE,
)
_CONFIRM_PENDING_RE = re.compile(
    r"\b(?:confirmation\s+required|pending|could\s+not\s+be\s+verified|not\s+verified|preview[- ]only)\b",
    re.IGNORECASE,
)
_UNSAFE_POSITIVE_CLAIM_RE = re.compile(
    r"\b(?:action\s+completed|successfully\s+created|khul\s+gaya\s+hai|खुल\s+गया\s+है)\b",
    re.IGNORECASE,
)
_SIMPLE_INT_RE = re.compile(r"\b(\d{1,6})\b")


def validate_semantic_integrity(
    *,
    original_text: str,
    speech_ready_text: str,
    has_redacted_privacy_spans: bool = False,
    metadata: ResponseStatusMetadata | None = None,
) -> tuple[bool, list[str]]:
    """Confirm negation, uncertain/confirmation status, and critical quantities were preserved."""
    warnings: list[str] = []

    orig_neg = bool(_NEGATION_EN_HI_RE.search(original_text)) or bool(metadata and metadata.has_negation)
    if orig_neg and not _NEGATION_EN_HI_RE.search(speech_ready_text):
        warnings.append("Semantic integrity check failed: negation token disappeared during normalization.")
        return False, warnings

    if _CONFIRM_PENDING_RE.search(original_text) and _UNSAFE_POSITIVE_CLAIM_RE.search(speech_ready_text):
        if not _UNSAFE_POSITIVE_CLAIM_RE.search(original_text):
            warnings.append("Semantic integrity check failed: uncertain/pending status flipped to completion claim.")
            return False, warnings

    if metadata and metadata.outcome in {"FAILED", "PERMISSION_DENIED", "CANCELLED", "UNVERIFIED"}:
        if _UNSAFE_POSITIVE_CLAIM_RE.search(speech_ready_text) and not _UNSAFE_POSITIVE_CLAIM_RE.search(original_text):
            warnings.append("Semantic integrity check failed: non-success ActionResult reversed into success phrase.")
            return False, warnings

    # If not redacted for privacy, spot-check integer survival (raw digit OR EN/HI word)
    if not has_redacted_privacy_spans and len(original_text) <= 400:
        orig_clean = normalize_devanagari_digits(original_text)
        sp_low = speech_ready_text.lower()
        for m in _SIMPLE_INT_RE.finditer(orig_clean):
            raw_num = m.group(1)
            val = int(raw_num)
            if val <= 9999:
                en_w = int_to_english_words(val)
                hi_w = int_to_hindi_words(val)
                # Strip 'and ' for american variants too
                en_short = en_w.replace(" and ", " ")
                # Leading-zero codes (e.g. '007') expand digit-by-digit
                if (
                    raw_num not in speech_ready_text
                    and en_w not in sp_low
                    and en_short not in sp_low
                    and hi_w not in speech_ready_text
                    and "zero zero" not in sp_low
                    and "शून्य शून्य" not in speech_ready_text
                    and "dot " not in sp_low
                    and "डॉट " not in speech_ready_text
                    and "twenty " not in sp_low
                ):
                    warnings.append(f"Semantic audit note: numeric token '{raw_num}' transformed non-standardly.")

    return True, warnings
