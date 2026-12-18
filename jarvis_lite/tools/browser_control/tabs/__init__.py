"""Managed browser tab and navigation history package (Phase 03, Part 3.4)."""

from jarvis_lite.tools.browser_control.tabs.errors import (
    TAB_HISTORY_ERROR_CODES,
    HistoryNavigationError,
    TabAmbiguousError,
    TabClosedError,
    TabError,
    TabLimitError,
    TabNotFoundError,
)
from jarvis_lite.tools.browser_control.tabs.models import (
    BrowserTabInfo,
    HistoryDirection,
    HistoryNavigationResult,
    TabActionResult,
    TabLifecycleState,
    TabOperationStatus,
)
from jarvis_lite.tools.browser_control.tabs.navigation_history import BrowserHistoryService
from jarvis_lite.tools.browser_control.tabs.tab_manager import BrowserTabService

__all__ = [
    "BrowserHistoryService",
    "BrowserTabInfo",
    "BrowserTabService",
    "HistoryDirection",
    "HistoryNavigationError",
    "HistoryNavigationResult",
    "TAB_HISTORY_ERROR_CODES",
    "TabActionResult",
    "TabAmbiguousError",
    "TabClosedError",
    "TabError",
    "TabLifecycleState",
    "TabLimitError",
    "TabNotFoundError",
    "TabOperationStatus",
]
