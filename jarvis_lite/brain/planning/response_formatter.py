"""Deterministic user-facing response templates strictly grounded in actual execution evidence."""

from __future__ import annotations

from jarvis_lite.brain.planning.action_schema import (
    AIProposal,
    AIProposalKind,
    AuthorizationDecision,
    AuthorizationStatus,
    ProposalValidationReport,
)
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult


def format_proposal_outcome_message(
    *,
    proposal: AIProposal | None,
    validation: ProposalValidationReport | None = None,
    authorization: AuthorizationDecision | None = None,
    action_result: ActionResult | None = None,
) -> str:
    """Format strictly truthful status messages without letting the LLM invent execution claims."""
    if action_result is not None:
        tid = action_result.tool_id
        out = action_result.outcome
        if out == ActionOutcome.VERIFIED or out == ActionOutcome.ADJUSTED_VALUE_VERIFIED:
            if tid == "apps.open":
                app = action_result.observed_state.get("alias") or action_result.observed_state.get("display_name") or "application"
                return f"Bilkul sir, {app} open kar diya hai."
            return f"Done: {action_result.safe_message}"
        if out == ActionOutcome.INPUT_SUBMITTED:
            return f"Request submit ho gayi ({action_result.safe_message})."
        if out == ActionOutcome.UNVERIFIED:
            return f"Sir, {tid} execute karne ki request bhej di hai, lekin final state verify nahi ho payi ({action_result.safe_message})."
        if out == ActionOutcome.PARTIALLY_EXECUTED:
            return f"Sir, {tid} partially complete hua: {action_result.safe_message}"
        if out == ActionOutcome.PERMISSION_DENIED:
            return f"Sir, is operation ki permission approved nahi hai ({action_result.safe_message})."
        if out == ActionOutcome.CANCELLED:
            return "Operation cancelled; koi pending action execute nahi hua."
        return f"Sir, action complete nahi ho paya ({action_result.error_code or out.value}): {action_result.safe_message}"

    if validation is not None and not validation.valid:
        return (
            f"Sir, local AI ne invalid action propose kiya ({validation.error_code}). "
            f"Maine koi desktop operation execute nahi kiya. ({validation.message})"
        )

    if proposal is None:
        return "Local AI could not produce a valid proposal; no desktop action executed."

    if proposal.kind == AIProposalKind.ANSWER:
        return proposal.text or ""
    if proposal.kind == AIProposalKind.CLARIFICATION:
        return proposal.question or "Kripya apna command thoda clear karein."
    if proposal.kind == AIProposalKind.UNSUPPORTED:
        return proposal.reason or "Yeh operation abhi supported nahi hai."

    if authorization is not None:
        if authorization.status == AuthorizationStatus.CONFIRMATION_REQUIRED:
            return authorization.confirmation_prompt or authorization.message
        if authorization.status == AuthorizationStatus.PREVIEW_ONLY:
            return (
                f"Preview-only proposal: {proposal.tool_id}({proposal.arguments}) — "
                "no desktop action executed."
            )
        if authorization.status == AuthorizationStatus.DENIED:
            return f"Sir, is operation ki permission approved nahi hai ({authorization.message})."

    return f"Proposed: {proposal.tool_id}({proposal.arguments})"
