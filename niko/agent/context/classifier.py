"""Follow-up intent classifier integrating clarification state (Phase 09 Part 9.3)."""

from __future__ import annotations

from niko.agent.context.models import (
    ClarificationState,
    FollowUpCategory,
    ParsedReference,
)
from niko.agent.context.reference_parser import parse_contextual_reference


def classify_followup_intent(
    user_text: str,
    *,
    active_clarification: ClarificationState | None = None,
) -> ParsedReference:
    """Classify whether user_text is an independent command, follow-up, or clarification."""
    parsed = parse_contextual_reference(user_text)
    if active_clarification is not None and parsed.category in {
        FollowUpCategory.INDEPENDENT_COMMAND,
        FollowUpCategory.ORDINAL_FOLLOWUP,
        FollowUpCategory.DEICTIC_FOLLOWUP,
    }:
        low = user_text.strip().lower()
        # Treat short answers like "haan", "second one", "chrome mein" as clarification responses
        if len(low.split()) <= 4 and low in {"haan", "yes", "ha", "chrome", "notepad", "cancel"}:
            return ParsedReference(
                category=FollowUpCategory.CLARIFICATION_RESPONSE,
                payload_text=user_text.strip(),
            )
    return parsed
