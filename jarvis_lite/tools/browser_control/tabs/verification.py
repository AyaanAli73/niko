"""Verification helpers for managed browser tabs and navigation history transitions."""

from __future__ import annotations

from collections.abc import Sequence

from jarvis_lite.tools.browser_control.models import BrowserVerificationLevel
from jarvis_lite.tools.browser_control.tabs.models import (
    BrowserTabInfo,
    HistoryDirection,
)


def verify_tab_selected(
    tabs: Sequence[BrowserTabInfo],
    *,
    expected_page_id: str,
) -> tuple[bool, BrowserVerificationLevel, BrowserTabInfo | None]:
    """Confirm via live tab state that expected_page_id is present, open, and active."""
    for tab in tabs:
        if tab.page_id == expected_page_id and not tab.is_closed and tab.is_active:
            return True, BrowserVerificationLevel.VERIFIED, tab
    return False, BrowserVerificationLevel.FAILED, None


def verify_tab_closed(
    tabs: Sequence[BrowserTabInfo],
    *,
    closed_page_id: str,
) -> tuple[bool, BrowserVerificationLevel]:
    """Confirm via live tab inventory that closed_page_id is no longer among open managed tabs."""
    for tab in tabs:
        if tab.page_id == closed_page_id and not tab.is_closed:
            return False, BrowserVerificationLevel.FAILED
    return True, BrowserVerificationLevel.VERIFIED


def verify_history_transition(
    *,
    direction: HistoryDirection,
    previous_url: str | None,
    current_url: str | None,
    previous_generation: int,
    current_generation: int,
    navigated: bool,
) -> tuple[bool, BrowserVerificationLevel, str]:
    """Classify and verify a back/forward/reload transition from observed page state."""
    if not navigated and direction in {HistoryDirection.BACK, HistoryDirection.FORWARD}:
        msg = (
            "No previous browser history entry exists for this tab."
            if direction == HistoryDirection.BACK
            else "No forward browser history entry exists for this tab."
        )
        return False, BrowserVerificationLevel.FAILED, msg

    if direction == HistoryDirection.RELOAD:
        if current_generation > previous_generation and current_url:
            return True, BrowserVerificationLevel.VERIFIED, "Reload verified with updated page state."
        return False, BrowserVerificationLevel.PARTIAL, "Reload completed without generation increment."

    url_changed = (previous_url or "") != (current_url or "")
    gen_changed = current_generation > previous_generation
    if navigated and (url_changed or gen_changed):
        return True, BrowserVerificationLevel.VERIFIED, f"History {direction.value} navigation verified."
    return False, BrowserVerificationLevel.PARTIAL, f"History {direction.value} requested without observable state change."
