"""Read-only Playwright semantic locator matching & live DOM freshness check (Part 8.2)."""

from __future__ import annotations

from typing import Any

from jarvis_lite.vision.browser.models import SemanticLocatorDescriptor


def check_locator_match_and_token(
    page: Any,
    descriptor: SemanticLocatorDescriptor,
) -> tuple[int, str | None]:
    """Use Playwright semantic locators read-only to count matches and read WeakMap token."""
    if descriptor.approved_test_id:
        loc = page.get_by_test_id(descriptor.approved_test_id)
    elif descriptor.approved_dom_id:
        loc = page.locator(f"#{descriptor.approved_dom_id}")
    elif descriptor.role and descriptor.safe_accessible_name:
        loc = page.get_by_role(descriptor.role, name=descriptor.safe_accessible_name, exact=descriptor.exact_match)
    elif descriptor.safe_accessible_name:
        loc = page.get_by_text(descriptor.safe_accessible_name, exact=descriptor.exact_match)
    else:
        return 0, None

    count = int(loc.count())
    if count != 1:
        return count, None
    token = loc.first.evaluate(
        "(el) => (window.__jarvisObsWeakMap ? (window.__jarvisObsWeakMap.get(el) || null) : null)"
    )
    return 1, (str(token) if token else None)
