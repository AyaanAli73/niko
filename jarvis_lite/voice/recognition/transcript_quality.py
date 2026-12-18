"""Recognition quality assessment, silence hallucination detection, and review policy."""

from __future__ import annotations

import re
from dataclasses import dataclass

from jarvis_lite.voice.recognition.models import RecognitionMetrics, TranscriptStatus

# Known Whisper silence/non-speech placeholder markers emitted verbatim by whisper.cpp
_SILENCE_PLACEHOLDERS = frozenset(
    {
        "[blank_audio]",
        "(blank audio)",
        "[silence]",
        "(silence)",
        "[music]",
        "(music)",
        "[applause]",
        "[laughter]",
        "[noise]",
        "...",
    }
)
_REPEAT_PHRASE_RE = re.compile(r"\b(\w+(?:\s+\w+){0,2})(?:\s+\1){2,}\b", re.IGNORECASE)


@dataclass(frozen=True)
class TranscriptQualityEvaluation:
    status: TranscriptStatus
    review_required: bool
    flags: tuple[str, ...]
    warnings: tuple[str, ...]


def evaluate_transcript_quality(
    *,
    raw_text: str,
    requested_language: str,
    detected_language: str | None,
    metrics: RecognitionMetrics,
    vad_quality_flags: tuple[str, ...],
    vad_uncertain: bool,
) -> TranscriptQualityEvaluation:
    """Assess recognition reliability honestly without rewriting raw recognized text."""
    flags: list[str] = list(vad_quality_flags)
    warnings: list[str] = []
    review_required = False

    norm_lower = raw_text.strip().lower()
    if not norm_lower:
        flags.append("EMPTY_TRANSCRIPT")
        return TranscriptQualityEvaluation(
            status=TranscriptStatus.EMPTY_TRANSCRIPT,
            review_required=True,
            flags=tuple(dict.fromkeys(flags)),
            warnings=("Whisper returned an empty transcript.",),
        )

    if norm_lower in _SILENCE_PLACEHOLDERS or (norm_lower.startswith("[") and norm_lower.endswith("]")):
        flags.append("SILENCE_MARKER_GENERATED")
        return TranscriptQualityEvaluation(
            status=TranscriptStatus.NO_SPEECH,
            review_required=True,
            flags=tuple(dict.fromkeys(flags)),
            warnings=("Whisper emitted a non-speech/silence placeholder marker.",),
        )

    if _REPEAT_PHRASE_RE.search(norm_lower):
        flags.append("REPEATED_PHRASE_LOOP")
        warnings.append("Suspicious repeated phrase detected; review transcript before using.")
        review_required = True

    if vad_uncertain or any(
        f in vad_quality_flags
        for f in (
            "LOW_SIGNAL_LEVEL",
            "EXCESSIVE_BACKGROUND_NOISE",
            "CLIPPING_DETECTED",
            "UTTERANCE_POSSIBLY_TRUNCATED",
            "UTTERANCE_TOO_SHORT",
            "BOUNDARY_ESTIMATE_UNCERTAIN",
        )
    ):
        review_required = True

    if requested_language in {"en", "hi"} and detected_language and detected_language != requested_language:
        flags.append("UNEXPECTED_DETECTED_LANGUAGE")
        warnings.append(f"Requested '{requested_language}' but Whisper reported '{detected_language}'.")
        review_required = True

    if not metrics.confidence_available:
        flags.append("CONFIDENCE_METADATA_UNAVAILABLE")
        # Require explicit review in Part 6.3 when native JSON omits confidence scores
        review_required = True
    else:
        if metrics.mean_no_speech_prob is not None and metrics.mean_no_speech_prob >= 0.65:
            flags.append("HIGH_NO_SPEECH_PROBABILITY")
            warnings.append(f"High Whisper no-speech probability ({metrics.mean_no_speech_prob:.2f}).")
            review_required = True
        if metrics.mean_logprob is not None and metrics.mean_logprob < -1.0:
            flags.append("LOW_RECOGNITION_LOGPROB")
            warnings.append(f"Low mean token log-probability ({metrics.mean_logprob:.2f}).")
            review_required = True

    status = (
        TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED
        if review_required
        else TranscriptStatus.TRANSCRIBED
    )
    return TranscriptQualityEvaluation(
        status=status,
        review_required=review_required,
        flags=tuple(dict.fromkeys(flags)),
        warnings=tuple(warnings),
    )
