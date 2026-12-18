"""Deterministic mapping from Microsoft UI Automation ControlType IDs to canonical types."""

from __future__ import annotations

from jarvis_lite.vision.models import CanonicalControlType

# Authoritative Microsoft UI Automation ControlType IDs (UIAutomationClient.h)
UIA_CONTROL_TYPE_MAP: dict[int, CanonicalControlType] = {
    50000: CanonicalControlType.BUTTON,
    50002: CanonicalControlType.CHECK_BOX,
    50003: CanonicalControlType.COMBO_BOX,
    50004: CanonicalControlType.EDIT,
    50005: CanonicalControlType.HYPERLINK,
    50008: CanonicalControlType.LIST,
    50007: CanonicalControlType.LIST_ITEM,
    50009: CanonicalControlType.MENU,
    50010: CanonicalControlType.MENU_BAR,
    50011: CanonicalControlType.MENU_ITEM,
    50013: CanonicalControlType.RADIO_BUTTON,
    50014: CanonicalControlType.SCROLL_BAR,
    50015: CanonicalControlType.SLIDER,
    50018: CanonicalControlType.TAB,
    50019: CanonicalControlType.TAB_ITEM,
    50020: CanonicalControlType.TEXT,
    50021: CanonicalControlType.TOOL_BAR,
    50023: CanonicalControlType.TREE,
    50024: CanonicalControlType.TREE_ITEM,
    50025: CanonicalControlType.CUSTOM,
    50030: CanonicalControlType.DOCUMENT,
    50032: CanonicalControlType.WINDOW,
    50033: CanonicalControlType.PANE,
}


def map_uia_control_type(native_id: int | None) -> CanonicalControlType:
    if native_id is None:
        return CanonicalControlType.UNKNOWN
    return UIA_CONTROL_TYPE_MAP.get(int(native_id), CanonicalControlType.UNKNOWN)
