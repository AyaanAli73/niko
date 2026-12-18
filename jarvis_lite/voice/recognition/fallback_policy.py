"""Bounded fallback policy for verified STT provider failures (never bypasses negation/denial)."""

from __future__ import annotations

import time
from dataclasses import dataclass

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.recognition.models import (
    RecognitionRequest,
    TranscriptResult,
    TranscriptStatus,
)
from jarvis_lite.voice.recognition.provider import BaseSpeechRecognitionProvider

_RECOVERABLE_FAILURE_CODES = frozenset(
    {
        "STT_TIMEOUT",
        "STT_PROCESSING_FAILED",
        "STT_RUNTIME_INCOMPATIBLE",
        "STT_RESOURCE_BLOCKED",
    }
)


@dataclass(frozen=True)
class FallbackDecision:
    allowed: bool
    reason: str
    fallback_provider_id: str | None = None


def evaluate_provider_fallback(
    *,
    config: JarvisConfig,
    primary_result: TranscriptResult,
    request: RecognitionRequest,
    fallback_provider: BaseSpeechRecognitionProvider | None,
    attempt_number: int,
    deadline_monotonic: float,
    command_already_executed: bool = False,
) -> FallbackDecision:
    """Permit at most one fallback attempt strictly for verified provider technical failures."""
    if command_already_executed:
        return FallbackDecision(False, "Already executed desktop action; fallback forbidden.")

    p_cfg = config.voice.providers
    if p_cfg.selection_mode != "verified_fallback" or not p_cfg.automatic_fallback:
        return FallbackDecision(False, "Manual provider selection policy active (automatic_fallback = false).")

    if attempt_number >= p_cfg.maximum_fallback_attempts:
        return FallbackDecision(False, "Maximum fallback attempt budget exhausted.")

    if fallback_provider is None or not fallback_provider.is_available():
        return FallbackDecision(False, "Approved fallback provider is unavailable.")

    if fallback_provider.provider_id == primary_result.provider_id:
        return FallbackDecision(False, "Fallback provider matches failed primary provider.")

    if time.monotonic() >= deadline_monotonic:
        return FallbackDecision(False, "Request deadline expired before fallback attempt.")

    if primary_result.status in {TranscriptStatus.CANCELLED, TranscriptStatus.AUDIO_REJECTED}:
        return FallbackDecision(False, f"Cannot fallback after {primary_result.status.value}.")

    if primary_result.error_code not in _RECOVERABLE_FAILURE_CODES:
        return FallbackDecision(
            False,
            f"Error '{primary_result.error_code}' is not eligible for technical provider fallback.",
        )

    # Language compatibility check: never feed Hindi request to EN-only Vosk or vice versa.
    req_lang = (request.requested_language or "auto").strip().lower()
    fb_id = fallback_provider.provider_id
    if fb_id == "vosk_hi" and req_lang not in {"auto", "hi"}:
        return FallbackDecision(False, "Vosk Hindi incompatible with non-Hindi language request.")
    if fb_id in {"vosk_en_us", "vosk_en_in"} and req_lang not in {"auto", "en", "en-us", "en-in"}:
        return FallbackDecision(False, f"{fb_id} incompatible with requested language '{req_lang}'.")

    return FallbackDecision(True, "Eligible verified fallback provider ready.", fallback_provider_id=fb_id)


def detect_critical_provider_conflict(
    primary: TranscriptResult,
    secondary: TranscriptResult,
) -> tuple[bool, str]:
    """Require clarification if two providers report different normalized critical values."""
    t1 = " ".join((primary.raw_text or "").strip().lower().split())
    t2 = " ".join((secondary.raw_text or "").strip().lower().split())
    if not t1 or not t2:
        return False, ""
    if t1 == t2:
        return False, ""
    # Extract digits or different non-stopword targets cleanly
    d1 = [tok for tok in t1.split() if tok.isdigit()]
    d2 = [tok for tok in t2.split() if tok.isdigit()]
    if d1 != d2:
        return True, f"Conflicting numeric tokens between '{primary.provider_id}' ({d1}) and '{secondary.provider_id}' ({d2})."
    return True, f"Providers '{primary.provider_id}' and '{secondary.provider_id}' disagree; clarification required."
