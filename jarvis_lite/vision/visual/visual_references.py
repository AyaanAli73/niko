"""Session-bound OCR word & line references with TTL & target-staleness checks."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable

from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.models import OCRConfidenceCategory, OCRObservation


@dataclass(frozen=True)
class OcrReferenceEntry:
    reference_id: str
    session_id: str
    observation_id: str
    kind: str  # "word" | "line"
    target_hwnd: int
    target_pid: int
    target_identity_fingerprint: str
    target_bounds: PhysicalBounds | None
    safe_display_text: str
    engine_confidence: float | None
    confidence_category: OCRConfidenceCategory
    original_image_bounds: PhysicalBounds
    physical_screen_bounds: PhysicalBounds | None
    created_at_monotonic: float
    expires_at_monotonic: float


class OcrReferenceStore:
    """In-memory session-bound store for Part 8.3 OCR observations and references."""

    def __init__(
        self,
        ttl_seconds: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = max(1.0, float(ttl_seconds))
        self._clock = clock
        self._lock = threading.RLock()
        self._latest_by_session: dict[str, OCRObservation] = {}
        self._refs_by_session: dict[str, dict[str, OcrReferenceEntry]] = {}
        self._target_bounds_by_obs: dict[str, PhysicalBounds | None] = {}

    def register_observation(
        self,
        observation: OCRObservation,
        target_bounds: PhysicalBounds | None = None,
    ) -> OCRObservation:
        now = self._clock()
        expires = now + self._ttl_seconds
        session_refs: dict[str, OcrReferenceEntry] = {}

        for word in observation.words:
            session_refs[word.word_reference] = OcrReferenceEntry(
                reference_id=word.word_reference,
                session_id=observation.session_id,
                observation_id=observation.observation_id,
                kind="word",
                target_hwnd=observation.target_hwnd,
                target_pid=observation.target_pid,
                target_identity_fingerprint=observation.target_identity_fingerprint,
                target_bounds=target_bounds,
                safe_display_text=word.safe_display_text,
                engine_confidence=word.engine_confidence,
                confidence_category=word.confidence_category,
                original_image_bounds=word.original_image_bounds,
                physical_screen_bounds=word.physical_screen_bounds,
                created_at_monotonic=now,
                expires_at_monotonic=expires,
            )

        for line in observation.lines:
            session_refs[line.line_reference] = OcrReferenceEntry(
                reference_id=line.line_reference,
                session_id=observation.session_id,
                observation_id=observation.observation_id,
                kind="line",
                target_hwnd=observation.target_hwnd,
                target_pid=observation.target_pid,
                target_identity_fingerprint=observation.target_identity_fingerprint,
                target_bounds=target_bounds,
                safe_display_text=line.safe_recognized_text,
                engine_confidence=line.confidence_summary,
                confidence_category=OCRConfidenceCategory.UNKNOWN,
                original_image_bounds=line.image_bounds,
                physical_screen_bounds=None,
                created_at_monotonic=now,
                expires_at_monotonic=expires,
            )

        with self._lock:
            self._latest_by_session[observation.session_id] = observation
            self._refs_by_session[observation.session_id] = session_refs
            self._target_bounds_by_obs[observation.observation_id] = target_bounds
        return observation

    def get_latest_observation(self, session_id: str) -> OCRObservation | None:
        with self._lock:
            return self._latest_by_session.get(session_id)

    def resolve_reference(
        self,
        session_id: str,
        reference_id: str,
        current_hwnd: int | None = None,
        current_pid: int | None = None,
        current_fingerprint: str | None = None,
        current_bounds: PhysicalBounds | None = None,
    ) -> OcrReferenceEntry:
        norm_ref = (reference_id or "").strip().upper()
        with self._lock:
            session_refs = self._refs_by_session.get(session_id, {})
            entry = session_refs.get(norm_ref)
            if entry is None:
                # Check if it exists in another session -> reject cross-session access.
                for other_session, other_refs in self._refs_by_session.items():
                    if other_session != session_id and norm_ref in other_refs:
                        raise VisualObservationError(
                            "CAPTURE_PERMISSION_DENIED",
                            f"OCR reference '{norm_ref}' belongs to a different session.",
                        )
                raise VisualObservationError(
                    "REFERENCE_EXPIRED",
                    f"OCR reference '{norm_ref}' was not found in the active session.",
                )

        if self._clock() > entry.expires_at_monotonic:
            raise VisualObservationError(
                "REFERENCE_EXPIRED",
                f"OCR reference '{norm_ref}' has expired.",
            )

        if current_hwnd is not None and entry.target_hwnd and current_hwnd != entry.target_hwnd:
            raise VisualObservationError(
                "TARGET_CHANGED",
                f"Foreground window HWND changed since OCR observation ({entry.target_hwnd} -> {current_hwnd}).",
            )
        if current_pid is not None and entry.target_pid and current_pid != entry.target_pid:
            raise VisualObservationError(
                "TARGET_CHANGED",
                f"Foreground window PID changed since OCR observation ({entry.target_pid} -> {current_pid}).",
            )
        if (
            current_fingerprint
            and entry.target_identity_fingerprint
            and current_fingerprint != entry.target_identity_fingerprint
        ):
            raise VisualObservationError(
                "TARGET_CHANGED",
                "Target window identity fingerprint changed since OCR observation.",
            )
        if current_bounds is not None and entry.target_bounds is not None:
            if (
                current_bounds.left != entry.target_bounds.left
                or current_bounds.top != entry.target_bounds.top
                or current_bounds.right != entry.target_bounds.right
                or current_bounds.bottom != entry.target_bounds.bottom
            ):
                raise VisualObservationError(
                    "TARGET_CHANGED",
                    "Target window bounds moved or resized since OCR observation.",
                )
        return entry

    def clear_session(self, session_id: str) -> int:
        with self._lock:
            removed = len(self._refs_by_session.pop(session_id, {}))
            obs = self._latest_by_session.pop(session_id, None)
            if obs is not None:
                self._target_bounds_by_obs.pop(obs.observation_id, None)
            return removed
