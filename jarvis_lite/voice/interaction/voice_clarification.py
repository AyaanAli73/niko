"""Focused clarification generator distinguishing recognition, intent, target, literal, and context uncertainty."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jarvis_lite.voice.interaction.models import VoiceClarificationPrompt
from jarvis_lite.voice.normalization.models import NormalizedTranscript


def build_voice_clarification(
    *,
    category: str,
    question: str,
    norm: NormalizedTranscript | None = None,
    candidates: tuple[str, ...] = (),
    preserved_slots: dict[str, Any] | None = None,
    ttl_seconds: int = 120,
) -> VoiceClarificationPrompt:
    expires = (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat(timespec="seconds")
    return VoiceClarificationPrompt(
        clarification_id=f"vclr_{uuid.uuid4().hex[:10]}",
        category=category,
        question=question,
        candidates=candidates,
        preserved_slots=dict(preserved_slots if preserved_slots is not None else (norm.extracted_slots if norm else {})),
        transcript_id=norm.transcript_id if norm else "",
        revision=norm.revision if norm else 1,
        expires_at=expires,
    )


def format_missing_target_clarification(norm: NormalizedTranscript) -> VoiceClarificationPrompt:
    return build_voice_clarification(
        category="MISSING_TARGET",
        question="Sir, kaunsa application kholna hai?",
        norm=norm,
    )


def format_intent_ambiguity_clarification(
    norm: NormalizedTranscript,
    *,
    options: tuple[str, ...] = (),
    custom_question: str | None = None,
) -> VoiceClarificationPrompt:
    q = custom_question or "Sir, kripya clear karein: aap kaunsa exact action karwana chahte hain?"
    return build_voice_clarification(
        category="INTENT_AMBIGUITY",
        question=q,
        norm=norm,
        candidates=options,
    )


def format_stale_context_clarification(norm: NormalizedTranscript, reason: str | None = None) -> VoiceClarificationPrompt:
    return build_voice_clarification(
        category="STALE_CONTEXT",
        question=reason or "Sir, purani selection ab available nahi hai. Kripya target phir se bataiye.",
        norm=norm,
    )
