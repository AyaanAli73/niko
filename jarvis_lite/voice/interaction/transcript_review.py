"""Reviewed transcript state management guaranteeing raw_text immutability and stale invalidation."""

from __future__ import annotations

from jarvis_lite.voice.interaction.execution_policy import VoiceConfirmationManager
from jarvis_lite.voice.interaction.models import ReviewedTranscript
from jarvis_lite.voice.interaction.voice_session import VoiceCommandSession
from jarvis_lite.voice.normalization.models import DisplayMode
from jarvis_lite.voice.normalization.normalization_service import VoiceTranscriptNormalizer
from jarvis_lite.voice.recognition.models import TranscriptResult


class TranscriptReviewCoordinator:
    """Coordinates initial Whisper transcript inspection and safe user correction re-normalization."""

    def __init__(
        self,
        *,
        normalizer: VoiceTranscriptNormalizer,
        session: VoiceCommandSession,
        confirmations: VoiceConfirmationManager,
    ) -> None:
        self._normalizer = normalizer
        self._session = session
        self._confirmations = confirmations

    def prepare_from_result(
        self,
        tr: TranscriptResult,
        *,
        display_mode: DisplayMode | str | None = None,
    ) -> ReviewedTranscript:
        vad_uncertain = "BOUNDARY_ESTIMATE_UNCERTAIN" in tr.quality_flags or "NOISE_ESTIMATE_UNCERTAIN" in tr.quality_flags
        cancelled = tr.status.value == "CANCELLED" or tr.error_code == "STT_CANCELLED"
        norm = self._normalizer.normalize(
            tr.raw_text,
            transcript_id=tr.transcript_id,
            revision=1,
            language_hint=tr.detected_language or tr.requested_language,
            recognition_quality_flags=tr.quality_flags,
            vad_uncertain=vad_uncertain,
            display_mode=display_mode,
            cancelled=cancelled,
        )
        return ReviewedTranscript(
            transcript_id=tr.transcript_id,
            revision=1,
            raw_text=tr.raw_text,
            reviewed_text=tr.raw_text,
            display_text=norm.display_text,
            normalized=norm,
            reviewed_by_user=False,
            user_corrected=False,
            invalidated_previous=False,
            capture_id=tr.capture_id,
            utterance_id=tr.utterance_id,
            provider_id=tr.provider_id,
        )

    def prepare_from_raw_text(
        self,
        raw_text: str,
        *,
        transcript_id: str | None = None,
        language_hint: str = "auto",
        quality_flags: tuple[str, ...] = (),
        display_mode: DisplayMode | str | None = None,
    ) -> ReviewedTranscript:
        norm = self._normalizer.normalize(
            raw_text,
            transcript_id=transcript_id,
            revision=1,
            language_hint=language_hint,
            recognition_quality_flags=quality_flags,
            display_mode=display_mode,
        )
        return ReviewedTranscript(
            transcript_id=norm.transcript_id,
            revision=1,
            raw_text=raw_text,
            reviewed_text=raw_text,
            display_text=norm.display_text,
            normalized=norm,
            reviewed_by_user=False,
            user_corrected=False,
            invalidated_previous=False,
        )

    def apply_user_correction(
        self,
        previous: ReviewedTranscript,
        corrected_text: str,
        *,
        display_mode: DisplayMode | str | None = None,
    ) -> ReviewedTranscript:
        """Preserve original raw_text immutably, invalidate prior proposals/confirmations, and re-normalize."""
        self._confirmations.invalidate_for_transcript(previous.transcript_id)
        self._session.bump_generation()
        new_rev = previous.revision + 1

        norm = self._normalizer.normalize(
            previous.raw_text,
            transcript_id=previous.transcript_id,
            revision=new_rev,
            user_corrected_text=corrected_text,
            language_hint=previous.normalized.language_hint,
            recognition_quality_flags=previous.normalized.recognition_quality_flags,
            display_mode=display_mode,
        )
        return ReviewedTranscript(
            transcript_id=previous.transcript_id,
            revision=new_rev,
            raw_text=previous.raw_text,  # Raw Whisper transcript never overwritten!
            reviewed_text=corrected_text,
            display_text=norm.display_text,
            normalized=norm,
            reviewed_by_user=True,
            user_corrected=(corrected_text != previous.raw_text),
            invalidated_previous=True,
            capture_id=previous.capture_id,
            utterance_id=previous.utterance_id,
            provider_id=previous.provider_id,
        )
