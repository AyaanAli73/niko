"""Unit tests for in-memory SearchSessionStateManager and repeat-context rules."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.browser_control.search.search_state import SearchSessionStateManager


@pytest.mark.unit
def test_search_state_separates_requested_external_and_verified() -> None:
    mgr = SearchSessionStateManager()
    assert mgr.get_snapshot().last_verified_provider is None
    assert mgr.get_repeatable_target() is None

    # Failed attempt is only recorded as requested, never repeatable/verified
    mgr.record_requested(provider_id="google", query="fail", browser_mode="managed", outcome="NETWORK_ERROR")
    snap = mgr.get_snapshot()
    assert snap.last_requested_provider == "google"
    assert snap.last_verified_provider is None
    assert mgr.get_repeatable_target() is None

    # Accepted unmanaged external search can be repeated, while verified stays empty
    mgr.record_accepted_external(
        provider_id="youtube",
        query="blender",
        browser_mode="default",
        url="https://www.youtube.com/results?search_query=blender",
        outcome="SEARCH_NAVIGATION_REQUESTED",
    )
    snap2 = mgr.get_snapshot()
    assert snap2.last_accepted_provider == "youtube"
    assert snap2.last_verified_provider is None
    assert mgr.get_repeatable_target() == ("youtube", "blender", "default")

    # Verified managed search populates last_verified and per-provider
    mgr.record_verified(
        provider_id="google",
        query="C++ tutorial",
        url="https://www.google.com/search?q=C%2B%2B+tutorial",
        browser_mode="managed",
        session_id="bsess_1",
        page_id="P1",
        outcome="SEARCH_NAVIGATION_VERIFIED",
    )
    assert mgr.get_last_verified_for("google")["query"] == "C++ tutorial"
    assert mgr.get_last_verified_for("youtube") is None

    mgr.clear()
    assert mgr.get_snapshot().last_verified_provider is None
    assert mgr.get_repeatable_target() is None
