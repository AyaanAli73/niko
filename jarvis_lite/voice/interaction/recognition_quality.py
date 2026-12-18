"""Recognition quality gate inspecting TranscriptResult and audio metrics before routing."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.voice.recognition.models import TranscriptResult, TranscriptStatus

_CORRUPTION_FLAGS = frozenset({"INCOMPLETE_CAPTURE", "INPUT_OVERFLOW"})
_UNCERTAINTY_FLAGS = frozenset(
    {
        "LOW_SIGNAL_LEVEL",
        "EXCESSIVE_BACKGROUND_NOISE",
        "CLIPPING_DETECTED",
        "UTTERANCE_POSSIBLY_TRUNCATED",
        "UTTERANCE_TOO_SHORT",
        "BOUNDARY_ESTIMATE_UNCERTAIN",
        "NOISE_ESTIMATE_UNCERTAIN",
        "REPEATED_PHRASE_LOOP",
        "UNEXPECTED_DETECTED_LANGUAGE",
        "HIGH_NO_SPEECH_PROBABILITY",
        "LOW_LOGPROB_CONFIDENCE",
    }
)


@dataclass(frozen=True)
class QualityGateDecision:
    eligible_for_routing: bool
    recognition_uncertain: bool
    blocked_corrupted: bool
    cancelled: bool
    no_speech: bool
    error_code: str | None = None
    reasons: tuple[str, ...] = ()


def assess_recognition_for_routing(tr: TranscriptResult) -> QualityGateDecision:
    """Block cancelled, corrupted, and no-speech recordings; flag audio uncertainty honestly."""
    flags = set(tr.quality_flags)

    if tr.status == TranscriptStatus.CANCELLED or tr.error_code == "STT_CANCELLED":
        return QualityGateDecision(
            eligible_for_routing=False,
            recognition_uncertain=True,
            blocked_corrupted=False,
            cancelled=True,
            no_speech=False,
            error_code="VOICE_REQUEST_CANCELLED",
            reasons=("Cancelled recording/transcription is ineligible for voice execution.",),
        )

    if tr.status in {TranscriptStatus.AUDIO_REJECTED, TranscriptStatus.FAILED, TranscriptStatus.RESOURCE_BLOCKED}:
        return QualityGateDecision(
            eligible_for_routing=False,
            recognition_uncertain=True,
            blocked_corrupted=True,
            cancelled=False,
            no_speech=False,
            error_code="TRANSCRIPT_INVALID",
            reasons=(tr.message or "Speech capture or recognition failed.",),
        )

    if tr.status in {TranscriptStatus.NO_SPEECH, TranscriptStatus.EMPTY_TRANSCRIPT}:
        return QualityGateDecision(
            eligible_for_routing=False,
            recognition_uncertain=False,
            blocked_corrupted=False,
            cancelled=False,
            no_speech=True,
            error_code="TRANSCRIPT_EMPTY",
            reasons=("No intelligible speech recognized.",),
        )

    if flags & _CORRUPTION_FLAGS:
        return QualityGateDecision(
            eligible_for_routing=False,
            recognition_uncertain=True,
            blocked_corrupted=True,
            cancelled=False,
            no_speech=False,
            error_code="TRANSCRIPT_RECOGNITION_UNCERTAIN",
            reasons=(f"Corrupted audio flag(s) present: {', '.join(sorted(flags & _CORRUPTION_FLAGS))}",),
        )

    uncertain_hits = sorted(flags & _UNCERTAINTY_FLAGS)
    if uncertain_hits or tr.review_required:
        return QualityGateDecision(
            eligible_for_routing=True,
            recognition_uncertain=True,
            blocked_corrupted=False,
            cancelled=False,
            no_speech=False,
            reasons=tuple(uncertain_hits) or ("Explicit transcript review required before acting.",),
        )

    return QualityGateDecision(
        eligible_for_routing=True,
        recognition_uncertain=False,
        blocked_corrupted=False,
        cancelled=False,
        no_speech=False,
    )
