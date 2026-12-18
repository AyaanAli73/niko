"""Tests for Part 8.3 session-bound OCR references, TTL expiry, and target staleness."""

from __future__ import annotations

import pytest

from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.models import OCRConfidenceCategory, OCRObservation, OCRWord
from jarvis_lite.vision.visual.visual_references import OcrReferenceStore


def _make_obs(session_id: str = "s1") -> OCRObservation:
    w = OCRWord(
        word_reference="O001",
        raw_recognized_text="Save",
        safe_display_text="Save",
        engine_confidence=95.0,
        confidence_category=OCRConfidenceCategory.HIGH,
        block_number=1,
        paragraph_number=1,
        line_number=1,
        word_number=1,
        processed_image_bounds=PhysicalBounds(left=10, top=10, right=50, bottom=30),
        original_image_bounds=PhysicalBounds(left=10, top=10, right=50, bottom=30),
        physical_screen_bounds=PhysicalBounds(left=110, top=110, right=150, bottom=130),
        screen_mapping_verified=True,
    )
    return OCRObservation(
        observation_id="obs-1",
        request_id="req-1",
        session_id=session_id,
        target_hwnd=1001,
        target_pid=2002,
        target_identity_fingerprint="fp-a",
        words=(w,),
        word_count=1,
    )


def test_cross_session_and_ttl_and_target_change() -> None:
    now = [100.0]
    store = OcrReferenceStore(ttl_seconds=10.0, clock=lambda: now[0])
    bounds = PhysicalBounds(left=100, top=100, right=500, bottom=400)
    store.register_observation(_make_obs("s1"), target_bounds=bounds)

    # Valid lookup
    entry = store.resolve_reference(
        "s1",
        "O001",
        current_hwnd=1001,
        current_pid=2002,
        current_fingerprint="fp-a",
        current_bounds=bounds,
    )
    assert entry.safe_display_text == "Save"

    # Cross-session rejected
    with pytest.raises(VisualObservationError) as exc_cross:
        store.resolve_reference("s2", "O001")
    assert exc_cross.value.code == "CAPTURE_PERMISSION_DENIED"

    # Target changed (window moved)
    moved = PhysicalBounds(left=150, top=100, right=550, bottom=400)
    with pytest.raises(VisualObservationError) as exc_moved:
        store.resolve_reference("s1", "O001", current_hwnd=1001, current_bounds=moved)
    assert exc_moved.value.code == "TARGET_CHANGED"

    # TTL expired
    now[0] = 112.0
    with pytest.raises(VisualObservationError) as exc_exp:
        store.resolve_reference("s1", "O001")
    assert exc_exp.value.code == "REFERENCE_EXPIRED"
