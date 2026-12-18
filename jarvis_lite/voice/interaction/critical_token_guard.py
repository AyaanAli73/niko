"""Critical token guard auditing intent verbs, numbers, negations, literals, and app aliases."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.voice.normalization.models import (
    CriticalTokenCategory,
    NormalizationStatus,
    NormalizedTranscript,
)


@dataclass(frozen=True)
class CriticalTokenAudit:
    safe_to_route: bool
    requires_clarification: bool
    clarification_category: str | None = None
    clarification_question: str | None = None
    candidates: tuple[str, ...] = ()
    error_code: str | None = None
    reasons: tuple[str, ...] = ()


def audit_critical_tokens(
    norm: NormalizedTranscript,
    *,
    recognition_uncertain: bool = False,
    reviewed_by_user: bool = False,
) -> CriticalTokenAudit:
    """Evaluate NormalizedTranscript critical tokens and prevent silent guessing."""
    if norm.status == NormalizationStatus.CANCELLED:
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=False,
            error_code="VOICE_REQUEST_CANCELLED",
            reasons=("Cancelled transcript cannot be routed.",),
        )

    if norm.status == NormalizationStatus.NO_SPEECH:
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=False,
            error_code="TRANSCRIPT_EMPTY",
            reasons=("Empty or silence marker transcript.",),
        )

    if norm.status == NormalizationStatus.INVALID_TRANSCRIPT:
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=False,
            error_code=norm.error_code or "TRANSCRIPT_INVALID",
            reasons=norm.warnings or ("Invalid transcript.",),
        )

    if norm.is_negated:
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=False,
            error_code="TRANSCRIPT_NEGATION_DETECTED",
            reasons=("Negation token preserved; positive action suppressed.",),
        )

    if norm.is_confirmation_phrase:
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=False,
            error_code="VOICE_CONFIRMATION_UNTRUSTED",
            reasons=("Spoken confirmation words ('haan'/'yes'/'kar do') cannot independently authorize mutations.",),
        )

    if norm.is_compound:
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=False,
            error_code="COMPOUND_COMMAND_UNSUPPORTED",
            reasons=("Unsupported compound voice command.",),
        )

    slots = norm.extracted_slots
    if slots.get("destructive_detected"):
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=False,
            error_code="VOICE_EXECUTION_BLOCKED",
            reasons=("Destructive actions via voice are disabled by security policy.",),
        )

    # Check unregistered explicit application (e.g. Blender) cleanly without faking availability
    if "application_alias" in slots and not slots.get("application_registered", True):
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=False,
            error_code="VOICE_EXECUTION_BLOCKED",
            reasons=(f"Application '{slots['application_alias']}' is not registered/available on this system.",),
        )

    # Unreviewed spelling candidates (e.g. 'C plus plus' -> 'C++') or number ambiguity
    if norm.error_code == "TRANSCRIPT_NUMBER_AMBIGUOUS":
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=True,
            clarification_category="INTENT_AMBIGUITY",
            clarification_question=norm.clarification_reason or "Sir, exact numeric value clarify kar dijiye.",
            error_code="TRANSCRIPT_NUMBER_AMBIGUOUS",
            reasons=("Numeric value ambiguity requires clarification.",),
        )

    if norm.error_code == "TRANSCRIPT_ALIAS_AMBIGUOUS" and not reviewed_by_user:
        cands = tuple(slots.get("fuzzy_application_candidates") or ())
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=True,
            clarification_category="MISSING_TARGET",
            clarification_question=norm.clarification_reason or "Sir, exact application naam confirm karein.",
            candidates=cands,
            error_code="TRANSCRIPT_ALIAS_AMBIGUOUS",
            reasons=("Fuzzy application suggestion requires explicit user confirmation.",),
        )

    if norm.error_code == "TRANSCRIPT_LITERAL_AMBIGUOUS" and not reviewed_by_user:
        cands = tuple(
            c
            for sp in norm.literal_spans
            for c in sp.spelling_candidates
        )
        return CriticalTokenAudit(
            safe_to_route=False,
            requires_clarification=True,
            clarification_category="LITERAL_SPELLING",
            clarification_question=norm.clarification_reason or "Sir, exact spelling confirm kar dijiye.",
            candidates=cands,
            error_code="TRANSCRIPT_LITERAL_AMBIGUOUS",
            reasons=("Spoken literal spelling candidate requires confirmation.",),
        )

    # If Whisper audio metrics/noise flagged uncertainty on a numeric or target command without user confirmation yet:
    if recognition_uncertain and not reviewed_by_user:
        has_critical_num = any(
            ct.category in {CriticalTokenCategory.NUMERIC_VALUE, CriticalTokenCategory.RELATIVE_ADJUSTMENT}
            for ct in norm.critical_tokens
        )
        if has_critical_num and "numeric_value" in slots:
            val = slots["numeric_value"]
            return CriticalTokenAudit(
                safe_to_route=True,  # still build preview cleanly, while prompting focused recognition confirmation
                requires_clarification=True,
                clarification_category="RECOGNITION_UNCERTAINTY",
                clarification_question=f"Sir, maine {val} suna hai. Kya ye correct hai?",
                candidates=(str(val),),
                error_code="TRANSCRIPT_RECOGNITION_UNCERTAIN",
                reasons=("Acoustic or confidence uncertainty detected on numeric parameter.",),
            )

    return CriticalTokenAudit(safe_to_route=True, requires_clarification=False)
