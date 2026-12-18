"""Bounded clarification builder and validator for Part 9.3 context."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable

from niko.agent.context.models import ClarificationState


class ContextClarificationManager:
    """Creates and validates short-lived, generation-bound clarification prompts."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._timeout = max(5.0, float(timeout_seconds))
        self._clock = clock

    def build_clarification(
        self,
        *,
        job_id: str,
        reason_code: str,
        context_generation: int,
        original_request: str,
        candidate_ids: tuple[str, ...] = (),
        detail: str = "",
        count: int = 0,
        app_name: str = "",
    ) -> ClarificationState:
        now = self._clock()
        if reason_code == "MISSING_CONTEXT":
            question = "Kis search result ya item ki baat kar rahe ho?"
        elif reason_code == "EXPIRED_CONTEXT":
            question = "Purane search results ab valid nahi hain. Dobara search karun?"
        elif reason_code == "APPLICATION_CHANGED":
            question = (
                f"Abhi doosri application active hai. {app_name} mein hi continue karun?"
                if app_name
                else "Active application badal gayi hai. Kaunsi application mein continue karun?"
            )
        elif reason_code == "MULTIPLE_RESULT_SETS":
            question = f"Kaunsa result set use karun: {detail}?" if detail else "Kaunsa search result set use karun?"
        elif reason_code == "OUT_OF_RANGE":
            question = f"Mujhe abhi sirf {count} valid results mile hain. Kaunsa result open karna hai?"
        elif reason_code == "UNCERTAIN_TRANSCRIPT":
            question = "Aapka reference clear nahi ho paya — kaunsa result number chahiye?"
        else:
            question = detail or "Please clarify which target you mean."

        return ClarificationState(
            clarification_id=f"clr_{uuid.uuid4().hex[:10]}",
            job_id=job_id,
            reason_code=reason_code,
            question=question,
            candidate_ids=candidate_ids,
            context_generation=context_generation,
            expected_response_type="candidate_or_target",
            created_at_monotonic=now,
            expires_at_monotonic=now + self._timeout,
            original_request=original_request,
        )

    def validate_response(
        self,
        state: ClarificationState | None,
        *,
        response_text: str,
        current_generation: int,
    ) -> tuple[bool, str]:
        if state is None:
            return False, "No active clarification state."
        now = self._clock()
        if now > state.expires_at_monotonic:
            return False, "Clarification expired."
        if state.context_generation != current_generation:
            return False, "Context changed while waiting for clarification."
        low = response_text.strip().lower()
        if low in {"yes", "haan", "ha", "ok"} and len(state.candidate_ids) > 1:
            return False, "Ambiguous yes/haan cannot select among multiple candidates."
        return True, "Clarification response valid."
