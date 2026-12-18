"""Negation and compound-command detection respecting protected literal spans."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from jarvis_lite.brain.negation import classify_unquoted_safety
from jarvis_lite.voice.normalization.models import LiteralSpan

_STANDALONE_CANCEL_NEGATION_RE = re.compile(
    r"^(?:rehne\s+do|rehnedo|chhodo|chor\s+do|रहने\s+दो|छोड़ो|मत\s+करो|mat\s+karo|"
    r"nahi\s+karna|नहीं\s+करना|nothing|never\s+mind|don't\s+do\s+that|do\s+not\s+do\s+that)$",
    re.IGNORECASE,
)

_VOICE_NEGATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:do\s+not|don't|dont|never|mat|nahi|nahin|मत|नहीं)\s+", re.IGNORECASE),
    re.compile(
        r"(?:\b(?:mat|nahi|nahin)\s+(?:kholo|khol|kholna|band\s+karo|karo|karna|chalao|likho|banao|badhao|ghatao|kam\s+karo|dhundo|khojo)\b|"
        r"(?:kholna|band\s+karna|chalana|likhna|banana|karna)\s+(?:mat|nahi|nahin)\b|"
        r"मत\s*(?:खोलो|खोलना|करो|करना|चलाओ|लिखो|बनाओ|बंद\s*करो)|"
        r"नहीं\s*(?:खोलना|करना|चलाना|बंद\s*करना))",
        re.IGNORECASE,
    ),
)

_CONFIRMATION_WORDS_RE = re.compile(
    r"^(?:haan|ha|hanji|haan\s+ji|yes|yeah|yep|ok|okay|kar\s+do|theek\s+hai|thik\s+hai|सही\s+है|हाँ|हां|जी\s*हाँ)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VoiceNegationResult:
    is_negated: bool = False
    is_compound: bool = False
    is_conflicting: bool = False
    is_confirmation_phrase: bool = False
    matched_tokens: tuple[tuple[str, int, int], ...] = ()
    error_code: str | None = None
    reason: str | None = None


def evaluate_voice_negation(
    working_text: str,
    *,
    literal_spans: tuple[LiteralSpan, ...] = (),
    base_offset: int = 0,
) -> VoiceNegationResult:
    """Detect negation outside protected literals; never treat literal negation as a command negation."""
    cleaned = " ".join(working_text.strip().split())
    low_bare = cleaned.rstrip(".।?! ").lower()

    if _CONFIRMATION_WORDS_RE.match(low_bare):
        return VoiceNegationResult(
            is_confirmation_phrase=True,
            matched_tokens=((cleaned, base_offset, base_offset + len(working_text)),),
        )

    # Replace protected literal spans with neutral placeholders before inspecting negation / compounds
    masked_chars = list(working_text)
    for idx, sp in enumerate(literal_spans):
        rel_s = sp.start_offset - base_offset
        rel_e = sp.end_offset - base_offset
        if 0 <= rel_s < rel_e <= len(masked_chars):
            masked_chars[rel_s:rel_e] = list(f" __VQL_{idx}__ ")
    masked = " ".join("".join(masked_chars).split()).rstrip(".।?! ")

    if _STANDALONE_CANCEL_NEGATION_RE.match(masked):
        return VoiceNegationResult(
            is_negated=True,
            matched_tokens=((working_text.strip(), base_offset, base_offset + len(working_text)),),
            error_code="TRANSCRIPT_NEGATION_DETECTED",
            reason="Voice transcript contains an explicit cancellation/negation phrase ('rehne do' / 'mat karo').",
        )

    # Reuse authoritative Phase 05 classifier on literal-masked command text
    p5 = classify_unquoted_safety(masked)
    if p5.is_negated:
        neg_hits: list[tuple[str, int, int]] = []
        for pat in _VOICE_NEGATION_PATTERNS:
            for m in pat.finditer(masked):
                neg_hits.append((m.group(0).strip(), m.start(), m.end()))
        return VoiceNegationResult(
            is_negated=True,
            matched_tokens=tuple(neg_hits) or ((masked, 0, len(masked)),),
            error_code="TRANSCRIPT_NEGATION_DETECTED",
            reason=p5.reason or "Negated instruction detected; no action will be proposed or executed.",
        )

    for pat in _VOICE_NEGATION_PATTERNS:
        m = pat.search(masked)
        if m:
            return VoiceNegationResult(
                is_negated=True,
                matched_tokens=((m.group(0).strip(), m.start(), m.end()),),
                error_code="TRANSCRIPT_NEGATION_DETECTED",
                reason="Negated voice instruction detected; action suppressed.",
            )

    if p5.is_conflicting_correction:
        return VoiceNegationResult(
            is_conflicting=True,
            error_code="CONFLICTING_INSTRUCTION",
            reason=p5.reason,
        )

    if p5.is_compound:
        # Single audio/brightness phrase "<target> <num> aur badhao/ghatao" uses 'aur' as "more", not compound actions
        masked_nfc = unicodedata.normalize("NFC", masked)
        hi_pat_nfc = unicodedata.normalize("NFC", r"(?:वॉल्यूम|आवाज़|ब्राइटनेस).*और\s*(?:बढ़ाओ|घटाओ|कम\s*करो)")
        if re.search(
            r"\b(?:volume|sound|audio|awaaz|brightness)\b.*\baur\s+(?:badhao|ghatao|kam\s+karo|kam\s+kar\s+do)\b",
            masked_nfc,
            re.IGNORECASE,
        ) or re.search(hi_pat_nfc, masked_nfc):
            return VoiceNegationResult()
        return VoiceNegationResult(
            is_compound=True,
            error_code="COMPOUND_COMMAND_UNSUPPORTED",
            reason=p5.reason,
        )

    return VoiceNegationResult()
