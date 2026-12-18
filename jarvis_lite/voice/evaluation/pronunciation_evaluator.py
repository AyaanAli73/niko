"""Pronunciation & technical/brand lexicon evaluator for Part 7.5."""

from __future__ import annotations

from jarvis_lite.voice.evaluation.tts_models import ListeningCase, PronunciationEvalResult
from jarvis_lite.voice.normalizer import SpeechNormalizer


def evaluate_pronunciation_case(
    case: ListeningCase,
    *,
    normalizer: SpeechNormalizer,
    strategy_override: str = "",
) -> PronunciationEvalResult:
    norm_res = normalizer.normalize(
        case.source_text,
        language=case.locale,
        strategy_override=strategy_override,
    )
    spoken = norm_res.speech_ready_text.strip()
    low_spk = spoken.lower()

    matched: list[str] = []
    issues: list[str] = []
    targets = case.expected_pronunciation_targets or ()
    variants = tuple(v.lower() for v in case.permitted_pronunciation_variants)

    for tgt in targets:
        if tgt.lower() in low_spk or any(v in low_spk for v in variants):
            matched.append(tgt)
        else:
            issues.append(f"Target '{tgt}' missing from spoken text '{spoken}'")

    return PronunciationEvalResult(
        case_id=case.case_id,
        passed=(len(issues) == 0 and bool(spoken)),
        spoken_text=spoken,
        strategy=norm_res.selected_strategy.value,
        matched_targets=tuple(matched),
        unmapped_issues=tuple(issues),
    )
