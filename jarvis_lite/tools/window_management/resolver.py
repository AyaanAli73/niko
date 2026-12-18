"""Deterministic window target resolution with multi-window ambiguity handling."""

from __future__ import annotations

import re
from dataclasses import dataclass

from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
from jarvis_lite.tools.window_management.discovery import WindowDiscoveryService
from jarvis_lite.tools.window_management.models import WindowInfo, WindowOperation

_SELECTION_ID_RE = re.compile(r"^W\d+$", re.IGNORECASE)


@dataclass(frozen=True)
class WindowResolution:
    """Result of resolving a window target string."""

    resolved: bool
    window: WindowInfo | None = None
    candidates: tuple[WindowInfo, ...] = ()
    error_code: str | None = None
    message: str = ""


class WindowTargetResolver:
    """Resolves W-IDs or application aliases to verified manageable windows."""

    def __init__(
        self,
        *,
        discovery: WindowDiscoveryService,
        app_resolver: ApplicationResolver,
    ) -> None:
        self._discovery = discovery
        self._app_resolver = app_resolver

    def resolve(
        self,
        target: str,
        *,
        operation: WindowOperation,
    ) -> WindowResolution:
        cleaned = target.strip()
        if not cleaned:
            return WindowResolution(
                resolved=False,
                error_code="INVALID_TARGET",
                message="Window target cannot be empty.",
            )

        # 1. Explicit temporary selection ID (e.g. "W1")
        if _SELECTION_ID_RE.match(cleaned):
            win, err = self._discovery.get_by_selection_id(cleaned)
            if err == "SELECTION_EXPIRED":
                return WindowResolution(
                    resolved=False,
                    error_code="SELECTION_EXPIRED",
                    message="Window selection list has expired. Please run 'windows' again.",
                )
            if win is None:
                return WindowResolution(
                    resolved=False,
                    error_code="INVALID_SELECTION_ID",
                    message=f"Window selection '{cleaned.upper()}' was not found. Run 'windows' first.",
                )
            return WindowResolution(resolved=True, window=win)

        # 2. Resolve registered application alias
        app_res = self._app_resolver.resolve(cleaned)
        if not app_res.found or app_res.definition is None:
            return WindowResolution(
                resolved=False,
                error_code=app_res.error_code or "UNKNOWN_APPLICATION",
                message=app_res.message,
            )

        app_def = app_res.definition
        matches = [
            w for w in self._discovery.find_by_application(app_def.app_id) if w.manageable
        ]
        if not matches:
            return WindowResolution(
                resolved=False,
                error_code="TARGET_NOT_FOUND",
                message=f"No manageable open window found for {app_def.display_name}.",
            )

        if len(matches) == 1:
            return WindowResolution(resolved=True, window=matches[0])

        # Multiple windows open:
        # For CLOSE (or if none is foreground), always require explicit selection!
        if operation != WindowOperation.CLOSE:
            fg = next((w for w in matches if w.foreground), None)
            if fg is not None:
                return WindowResolution(resolved=True, window=fg)

        return WindowResolution(
            resolved=False,
            candidates=tuple(matches),
            error_code="TARGET_AMBIGUOUS",
            message=(
                f"{app_def.display_name} has {len(matches)} open windows. "
                f"Specify a selection ID ({', '.join(w.window_id for w in matches)})."
            ),
        )
