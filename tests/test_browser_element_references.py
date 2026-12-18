"""Tests for Part 8.2 session-bound B001.. references, expiry, & navigation invalidation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from jarvis_lite.vision.browser.models import (
    BrowserControlRole,
    BrowserElementIdentity,
    BrowserElementObservation,
    BrowserObservation,
    SemanticLocatorDescriptor,
)
from jarvis_lite.vision.browser.reference_store import BrowserReferenceStore
from jarvis_lite.vision.models import ObservationStatus


def _b_obs(session_id: str, expires_at: str, nav_gen: int = 1) -> BrowserObservation:
    el = BrowserElementObservation(
        element_reference="B001",
        role=BrowserControlRole.BUTTON,
        safe_name="Save Draft",
        name_source="text",
        safe_identifier="btn-save",
        locator_descriptor=SemanticLocatorDescriptor("test_id", "button", "Save Draft", approved_test_id="btn-save"),
        identity_evidence=BrowserElementIdentity(
            trusted_session_id=session_id,
            browser_session_id="bs1",
            page_id="p1",
            navigation_generation=nav_gen,
            document_identity="doc1",
            observation_id="obs1",
            dom_node_token="node_1",
            expires_at=expires_at,
        ),
    )
    return BrowserObservation(
        observation_id="obs1",
        session_id=session_id,
        request_id="req1",
        managed_browser_session_id="bs1",
        page_id="p1",
        navigation_generation=nav_gen,
        document_identity="doc1",
        expires_at=expires_at,
        elements=(el,),
    )


def test_browser_reference_cross_session_expiry_and_navigation_invalidation() -> None:
    store = BrowserReferenceStore()
    future = (datetime.now(timezone.utc) + timedelta(seconds=20)).isoformat(timespec="seconds")
    store.register_observation(_b_obs("sess_a", future, nav_gen=3))

    ok_b, st_b, _, _ = store.resolve(session_id="sess_b", element_reference="B001")
    assert ok_b is False and st_b == ObservationStatus.ELEMENT_NOT_AVAILABLE

    ok_nav, st_nav, _, _ = store.resolve(
        session_id="sess_a",
        element_reference="B001",
        current_browser_session_id="bs1",
        current_page_id="p1",
        current_navigation_generation=4,
    )
    assert ok_nav is False and st_nav == ObservationStatus.TARGET_CHANGED

    past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(timespec="seconds")
    store.register_observation(_b_obs("sess_exp", past))
    ok_exp, st_exp, _, _ = store.resolve(session_id="sess_exp", element_reference="B001")
    assert ok_exp is False and st_exp == ObservationStatus.REFERENCE_EXPIRED
