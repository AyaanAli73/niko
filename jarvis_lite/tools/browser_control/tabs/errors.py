"""Error codes and exception classes for browser tab and history operations (Phase 03, Part 3.4)."""

from __future__ import annotations

from jarvis_lite.tools.browser_control.errors import BrowserError

TAB_HISTORY_ERROR_CODES = frozenset(
    {
        "TAB_NOT_FOUND",
        "TAB_TARGET_AMBIGUOUS",
        "TAB_INDEX_OUT_OF_RANGE",
        "TAB_LIMIT_REACHED",
        "TAB_CLOSED",
        "TAB_STATE_STALE",
        "TAB_ALREADY_SELECTED",
        "TAB_CLOSE_REQUIRES_CONFIRMATION",
        "TAB_POPUP_BLOCKED",
        "TAB_OPERATION_DISABLED",
        "HISTORY_CANNOT_GO_BACK",
        "HISTORY_CANNOT_GO_FORWARD",
        "HISTORY_NAVIGATION_FAILED",
        "HISTORY_REDIRECT_BLOCKED",
    }
)


class TabError(BrowserError):
    """Base error for managed browser tab operations."""

    def __init__(self, message: str, error_code: str = "TAB_NOT_FOUND") -> None:
        super().__init__(message, error_code=error_code)


class TabNotFoundError(TabError):
    """Raised when no managed tab matches the requested target."""

    def __init__(self, message: str, error_code: str = "TAB_NOT_FOUND") -> None:
        super().__init__(message, error_code=error_code)


class TabAmbiguousError(TabError):
    """Raised when multiple managed tabs match a title or host selector."""

    def __init__(self, message: str, error_code: str = "TAB_TARGET_AMBIGUOUS") -> None:
        super().__init__(message, error_code=error_code)


class TabLimitError(TabError):
    """Raised when opening a new tab exceeds configured max_managed_tabs."""

    def __init__(self, message: str, error_code: str = "TAB_LIMIT_REACHED") -> None:
        super().__init__(message, error_code=error_code)


class TabClosedError(TabError):
    """Raised when targeting a managed tab that has already been closed."""

    def __init__(self, message: str, error_code: str = "TAB_CLOSED") -> None:
        super().__init__(message, error_code=error_code)


class HistoryNavigationError(BrowserError):
    """Raised when browser back/forward/reload navigation cannot complete."""

    def __init__(self, message: str, error_code: str = "HISTORY_NAVIGATION_FAILED") -> None:
        super().__init__(message, error_code=error_code)
