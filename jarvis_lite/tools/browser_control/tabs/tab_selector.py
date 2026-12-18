"""Deterministic managed tab selection and ambiguity detection."""

from __future__ import annotations

from collections.abc import Sequence

from jarvis_lite.tools.browser_control.tabs.errors import (
    TabAmbiguousError,
    TabClosedError,
    TabError,
    TabNotFoundError,
)
from jarvis_lite.tools.browser_control.tabs.models import BrowserTabInfo


def _norm(value: str | None) -> str:
    return " ".join((value or "").strip().lower().split())


def resolve_tab_target(
    tabs: Sequence[BrowserTabInfo],
    *,
    page_id: str | None = None,
    index: int | None = None,
    title: str | None = None,
    host: str | None = None,
    expected_generation: int | None = None,
) -> BrowserTabInfo:
    """Resolve exactly one open managed tab or fail explicitly with a specific error code."""
    open_tabs = [t for t in tabs if not t.is_closed]
    if not open_tabs:
        raise TabNotFoundError("No open managed browser tabs exist.", error_code="TAB_NOT_FOUND")

    if page_id is not None:
        pid = page_id.strip()
        for tab in tabs:
            if tab.page_id == pid:
                if tab.is_closed:
                    raise TabClosedError(f"Managed tab '{pid}' is already closed.", error_code="TAB_CLOSED")
                if expected_generation is not None and tab.navigation_generation != expected_generation:
                    raise TabError(
                        f"Tab '{pid}' changed state before selection (generation {expected_generation} -> {tab.navigation_generation}).",
                        error_code="TAB_STATE_STALE",
                    )
                return tab
        raise TabNotFoundError(f"Managed tab '{pid}' was not found.", error_code="TAB_NOT_FOUND")

    if index is not None:
        if isinstance(index, bool) or not isinstance(index, int) or index < 1:
            raise TabError(
                f"Tab index must be a positive integer >= 1 (received {index!r}).",
                error_code="TAB_INDEX_OUT_OF_RANGE",
            )
        if index > len(open_tabs):
            raise TabError(
                f"Tab index {index} is out of range (only {len(open_tabs)} open managed tab(s)).",
                error_code="TAB_INDEX_OUT_OF_RANGE",
            )
        selected = open_tabs[index - 1]
        if expected_generation is not None and selected.navigation_generation != expected_generation:
            raise TabError(
                f"Tab #{index} ({selected.page_id}) changed state before selection.",
                error_code="TAB_STATE_STALE",
            )
        return selected

    norm_title = _norm(title)
    norm_host = _norm(host)
    if not norm_title and not norm_host:
        raise TabError(
            "Provide page_id, index, title, or host to identify a managed tab.",
            error_code="TAB_NOT_FOUND",
        )

    matches: list[BrowserTabInfo] = []
    for tab in open_tabs:
        t_ok = True
        h_ok = True
        if norm_title:
            tab_title = _norm(tab.title)
            t_ok = bool(tab_title) and (norm_title == tab_title or norm_title in tab_title)
        if norm_host:
            tab_host = _norm(tab.url_host)
            h_ok = bool(tab_host) and (tab_host == norm_host or tab_host.endswith("." + norm_host))
        if t_ok and h_ok:
            matches.append(tab)

    if not matches:
        desc = title or host or ""
        raise TabNotFoundError(
            f"No open managed tab matched '{desc}'.",
            error_code="TAB_NOT_FOUND",
        )

    if len(matches) > 1:
        # Prefer exact title match when multiple partial matches exist
        if norm_title:
            exact = [m for m in matches if _norm(m.title) == norm_title]
            if len(exact) == 1:
                matches = exact
        if len(matches) > 1:
            candidates = ", ".join(f"{m.page_id} (#{m.index}: {m.url_host or 'about:blank'})" for m in matches[:4])
            raise TabAmbiguousError(
                f"Multiple managed tabs match selector ({candidates}); specify tab index or page_id.",
                error_code="TAB_TARGET_AMBIGUOUS",
            )

    chosen = matches[0]
    if expected_generation is not None and chosen.navigation_generation != expected_generation:
        raise TabError(
            f"Matched tab '{chosen.page_id}' navigated before selection.",
            error_code="TAB_STATE_STALE",
        )
    return chosen


def resolve_relative_tab(
    tabs: Sequence[BrowserTabInfo],
    *,
    active_page_id: str | None,
    offset: int,
) -> BrowserTabInfo:
    """Resolve next (+1) or previous (-1) open managed tab cleanly with wrap-around."""
    open_tabs = [t for t in tabs if not t.is_closed]
    if not open_tabs:
        raise TabNotFoundError("No open managed browser tabs exist.", error_code="TAB_NOT_FOUND")
    if len(open_tabs) == 1:
        raise TabError(
            "Only one managed tab is currently open.",
            error_code="TAB_INDEX_OUT_OF_RANGE",
        )
    cur_idx = 0
    for idx, tab in enumerate(open_tabs):
        if tab.page_id == active_page_id or tab.is_active:
            cur_idx = idx
            break
    next_idx = (cur_idx + offset) % len(open_tabs)
    return open_tabs[next_idx]
