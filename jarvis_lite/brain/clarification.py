"""Structured clarification request builders."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from jarvis_lite.brain.models import ClarificationRequest


def build_clarification(
    *,
    originating_request_id: str,
    missing_slots: tuple[str, ...] = (),
    conflicting_slots: tuple[str, ...] = (),
    question: str,
    permitted_candidates: tuple[str, ...] = (),
    session_id: str = "",
    ttl_seconds: int = 120,
) -> ClarificationRequest:
    expires = (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat(timespec="seconds")
    return ClarificationRequest(
        clarification_id=f"clr_{uuid.uuid4().hex[:10]}",
        originating_request_id=originating_request_id,
        missing_slots=missing_slots,
        conflicting_slots=conflicting_slots,
        question=question,
        permitted_candidates=permitted_candidates,
        session_id=session_id,
        expires_at=expires,
    )
