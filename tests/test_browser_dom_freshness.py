"""Tests for Part 8.2 dynamic DOM node replacement & ambiguity freshness checks."""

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


def test_dynamic_node_replacement_and_ambiguous_match_rejected() -> None:
    store = BrowserReferenceStore()
    future = (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat(timespec="seconds")
    el = BrowserElementObservation(
        element_reference="B001",
        role=BrowserControlRole.BUTTON,
        safe_name="Dynamic Target",
        name_source="text",
        safe_identifier="btn-dynamic",
        locator_descriptor=SemanticLocatorDescriptor("test_id", "button", "Dynamic Target", approved_test_id="btn-dynamic"),
        identity_evidence=BrowserElementIdentity(
            trusted_session_id="s1",
            browser_session_id="bs1",
            page_id="p1",
            navigation_generation=1,
            document_identity="doc1",
            observation_id="obs1",
            dom_node_token="node_10",
            expires_at=future,
        ),
    )
    obs = BrowserObservation(
        observation_id="obs1",
        session_id="s1",
        request_id="req1",
        managed_browser_session_id="bs1",
        page_id="p1",
        navigation_generation=1,
        document_identity="doc1",
        expires_at=future,
        elements=(el,),
    )
    store.register_observation(obs)

    # Matching WeakMap token -> valid
    ok, st, _, _ = store.resolve(
        session_id="s1",
        element_reference="B001",
        current_browser_session_id="bs1",
        current_page_id="p1",
        current_navigation_generation=1,
        live_match_count=1,
        live_dom_node_token="node_10",
    )
    assert ok is True and st == ObservationStatus.OBSERVED

    # Replaced node -> different WeakMap token -> TARGET_CHANGED
    ok_rep, st_rep, _, _ = store.resolve(
        session_id="s1",
        element_reference="B001",
        current_browser_session_id="bs1",
        current_page_id="p1",
        current_navigation_generation=1,
        live_match_count=1,
        live_dom_node_token="node_99",
    )
    assert ok_rep is False and st_rep == ObservationStatus.TARGET_CHANGED

    # Multiple matches -> REFERENCE_AMBIGUOUS
    ok_amb, st_amb, _, _ = store.resolve(
        session_id="s1",
        element_reference="B001",
        live_match_count=2,
    )
    assert ok_amb is False and st_amb == ObservationStatus.REFERENCE_AMBIGUOUS
