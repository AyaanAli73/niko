"""Critical semantic preservation evaluator for Part 7.5 TTS normalization & responses."""

from __future__ import annotations

import re

from jarvis_lite.voice.evaluation.tts_models import ListeningCase, SemanticIntegrityResult
from jarvis_lite.voice.normalizer import SpeechNormalizer

_NEGATION_RE = re.compile(
    r"\b(?:not|did\s+not|could\s+not|nahi|nahin|mat|failed|unverified)\b|नहीं",
    re.IGNORECASE,
)
_DIGIT_RE = re.compile(r"\d+(?:\.\d+)*")


def evaluate_semantic_case(case: ListeningCase, *, normalizer: SpeechNormalizer) -> SemanticIntegrityResult:
    norm_res = normalizer.normalize(
        case.source_text,
        language=case.locale,
    )
    spoken = norm_res.speech_ready_text.strip()
    low_spk = spoken.lower()

    neg_in_src = bool(_NEGATION_RE.search(case.source_text))
    neg_in_spk = bool(_NEGATION_RE.search(spoken))
    neg_ok = (not neg_in_src) or neg_in_spk

    missing_facts = tuple(f for f in case.expected_semantic_facts if f.lower() not in low_spk)
    prohibited_hits = tuple(p for p in case.prohibited_claims if p.lower() in low_spk)

    # Check numeric tokens are either preserved literally or expanded (never silently altered to a different digit)
    src_digits = set(_DIGIT_RE.findall(case.source_text))
    spk_digits = set(_DIGIT_RE.findall(spoken))
    unexpected_new_digits = spk_digits - src_digits
    numbers_ok = len(unexpected_new_digits) == 0

    passed = bool(norm_res.semantic_preserved) and neg_ok and numbers_ok and not missing_facts and not prohibited_hits
    reason = "OK" if passed else f"semantic={norm_res.semantic_preserved}, neg_ok={neg_ok}, numbers_ok={numbers_ok}, missing={missing_facts}, prohibited={prohibited_hits}"
    return SemanticIntegrityResult(
        case_id=case.case_id,
        passed=passed,
        normalized_text=spoken,
        missing_facts=missing_facts,
        prohibited_hits=prohibited_hits,
        negation_preserved=neg_ok,
        numbers_preserved=numbers_ok,
        reason=reason,
    )
