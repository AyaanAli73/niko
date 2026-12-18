"""Bounded ambiguity detection & snapshot-locked clarification resolution."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass

from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.models import TargetCandidate, TargetRequest

_ORDINAL_MAP: dict[str, int] = {
    "1": 0,
    "first": 0,
    "pehla": 0,
    "pehla wala": 0,
    "1st": 0,
    "2": 1,
    "second": 1,
    "doosra": 1,
    "dusra": 1,
    "doosra wala": 1,
    "dusra wala": 1,
    "2nd": 1,
    "3": 2,
    "third": 2,
    "teesra": 2,
    "teesra wala": 2,
    "3rd": 2,
    "4": 3,
    "fourth": 3,
    "chautha": 3,
    "4th": 3,
    "5": 4,
    "fifth": 4,
    "paanchva": 4,
    "5th": 4,
}


@dataclass(frozen=True)
class ClarificationSnapshot:
    snapshot_id: str
    session_id: str
    request_id: str
    candidates: tuple[TargetCandidate, ...]
    created_at_monotonic: float
    expires_at_monotonic: float


class AmbiguityClarificationStore:
    """Stores immutable clarification snapshots so ordinals never silently hit reordered lists."""

    def __init__(self, ttl_seconds: float = 15.0, clock: object = time.monotonic) -> None:
        self._ttl_seconds = max(1.0, float(ttl_seconds))
        self._clock = clock  # type: ignore[assignment]
        self._lock = threading.RLock()
        self._snapshots: dict[str, ClarificationSnapshot] = {}

    def assess_and_store(
        self,
        *,
        request: TargetRequest,
        eligible_candidates: list[TargetCandidate],
        max_clarification_candidates: int = 5,
    ) -> tuple[bool, str, str]:
        """Return (clarification_needed, message, snapshot_id)."""
        if len(eligible_candidates) <= 1:
            return False, "", ""

        # If exact session element reference was requested and matches uniquely, not ambiguous
        if request.selected_element_reference:
            exact = [
                c
                for c in eligible_candidates
                if c.element_reference.upper() == request.selected_element_reference.upper()
            ]
            if len(exact) == 1:
                return False, "", ""

        # If there is a unique Tier 1..3 (exact/alias) match, Tier 4 fuzzy suggestions
        # should not turn an unambiguous exact match into TARGET_AMBIGUOUS.
        strong = [c for c in eligible_candidates if c.tier <= 3]
        if len(strong) == 1:
            return False, "", ""

        bounded = tuple(eligible_candidates[: max(2, int(max_clarification_candidates))])
        now = float(self._clock())  # type: ignore[operator]
        snap_id = f"clar_{uuid.uuid4().hex[:8]}"
        snap = ClarificationSnapshot(
            snapshot_id=snap_id,
            session_id=request.session_id,
            request_id=request.request_id,
            candidates=bounded,
            created_at_monotonic=now,
            expires_at_monotonic=now + self._ttl_seconds,
        )
        with self._lock:
            self._snapshots[snap_id] = snap

        options_desc = "; ".join(
            f"{idx}. {c.safe_name or c.control_role} ({c.scope_evidence or c.source_backend}, {c.element_reference})"
            for idx, c in enumerate(bounded, start=1)
        )
        msg = (
            f"Sir, {len(bounded)} matching targets mile hain: {options_desc}. "
            "Kaunsa select karna hai?"
        )
        return True, msg, snap_id

    def resolve_choice(
        self,
        *,
        session_id: str,
        snapshot_id: str,
        choice_text: str,
    ) -> TargetCandidate:
        with self._lock:
            snap = self._snapshots.get(snapshot_id)
        if snap is None:
            raise ScreenTargetingError("REFERENCE_EXPIRED", "Clarification snapshot not found.")
        if snap.session_id != session_id:
            raise ScreenTargetingError("PERMISSION_DENIED", "Clarification snapshot belongs to another session.")
        if float(self._clock()) > snap.expires_at_monotonic:  # type: ignore[operator]
            raise ScreenTargetingError("REFERENCE_EXPIRED", "Clarification snapshot has expired; refresh observation.")

        norm = (choice_text or "").strip().lower()
        if norm in _ORDINAL_MAP:
            idx = _ORDINAL_MAP[norm]
            if idx < len(snap.candidates):
                return snap.candidates[idx]
        for cand in snap.candidates:
            if cand.element_reference.lower() == norm or cand.candidate_id.lower() == norm:
                return cand
        raise ScreenTargetingError(
            "TARGET_AMBIGUOUS",
            f"Could not resolve clarification choice '{choice_text}' against snapshot {snapshot_id}.",
        )

    def clear_session(self, session_id: str) -> int:
        with self._lock:
            keys = [k for k, v in self._snapshots.items() if v.session_id == session_id]
            for k in keys:
                self._snapshots.pop(k, None)
            return len(keys)
