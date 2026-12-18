"""Phoneme compatibility validation & token-ID boundary checking against installed Kokoro vocab."""

from __future__ import annotations

import re

from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.phonemizer import (
    DualFrontendPhonemizer,
    tokenize_phonemes_to_kokoro_ids,
)
from jarvis_lite.voice.text_normalization.models import PhonemeValidationReport

# Reviewed lossless glyph normalizations for eSpeak IPA -> Kokoro v1.0 115-token vocabulary.
# Never deletes unknown phoneme letters or stress/length marks silently.
_SAFE_PHONEME_GLYPH_MAP: dict[str, str] = {
    "g": "ɡ",  # ASCII g -> IPA U+0261
    "-": "—",  # hyphen -> em-dash in Kokoro vocab
    "’": "'",
}


def prepare_text_for_espeak_frontend(text: str, *, language_tag: str) -> str:
    """Convert Devanagari danda punctuation to period pauses before phonemizing without touching plain text."""
    clean = (text or "").strip()
    if language_tag.startswith("hi"):
        clean = clean.replace("॥", ".").replace("।", ".")
    return re.sub(r"\s+", " ", clean).strip()


def apply_reviewed_phoneme_compatibility(phonemes: str, vocab: dict[str, int]) -> str:
    """Map only reviewed lossless glyph variants when missing from the pinned model vocabulary."""
    out: list[str] = []
    for ch in phonemes:
        if ch in vocab:
            out.append(ch)
        elif ch in _SAFE_PHONEME_GLYPH_MAP and _SAFE_PHONEME_GLYPH_MAP[ch] in vocab:
            out.append(_SAFE_PHONEME_GLYPH_MAP[ch])
        else:
            # Leave any unmapped character intact so tokenize_phonemes_to_kokoro_ids raises TTS_UNKNOWN_PHONEME
            out.append(ch)
    return "".join(out)


def phonemize_and_validate_segment(
    *,
    text: str,
    language_tag: str,
    vocab: dict[str, int],
    max_context_tokens: int = 510,
    phonemizer: DualFrontendPhonemizer | None = None,
    backend_factory: object | None = None,
) -> PhonemeValidationReport:
    """Phonemize text for a verified language frontend and validate every symbol against model vocab."""
    frontend_input = prepare_text_for_espeak_frontend(text, language_tag=language_tag)
    phon = phonemizer or DualFrontendPhonemizer(
        vocab=vocab,
        max_context_tokens=max_context_tokens,
        backend_factory=backend_factory,
    )
    try:
        backend = phon._get_espeak_backend(language_tag)
        raw_res = backend.phonemize([frontend_input], strip=True)
        raw_phon = str(raw_res[0] if isinstance(raw_res, list) and raw_res else raw_res).strip()
        compat_phon = apply_reviewed_phoneme_compatibility(raw_phon, vocab)
        token_ids = tokenize_phonemes_to_kokoro_ids(
            phonemes=compat_phon,
            vocab=vocab,
            max_context_tokens=max_context_tokens,
        )
        return PhonemeValidationReport(
            valid=True,
            frontend_name=f"espeakng:{'hi' if language_tag.startswith('hi') else language_tag}",
            phonemes=compat_phon,
            token_ids=token_ids,
            content_token_count=max(0, len(token_ids) - 2),
            vocab_size=len(vocab),
            max_context_tokens=max_context_tokens,
            rejected_symbols=(),
            error_code=None,
            message=f"Validated {max(0, len(token_ids) - 2)} phoneme tokens against {len(vocab)}-symbol Kokoro vocab.",
        )
    except TtsError as exc:
        rejected = tuple(sorted({c for c in locals().get("compat_phon", "") if c not in vocab and c not in ("\n", "\r", "\t")}))
        return PhonemeValidationReport(
            valid=False,
            frontend_name=f"espeakng:{'hi' if language_tag.startswith('hi') else language_tag}",
            phonemes=locals().get("compat_phon", ""),
            token_ids=(),
            content_token_count=0,
            vocab_size=len(vocab),
            max_context_tokens=max_context_tokens,
            rejected_symbols=rejected,
            error_code=exc.code,
            message=exc.message,
        )
