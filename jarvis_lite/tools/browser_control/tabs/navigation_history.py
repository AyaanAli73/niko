"""Managed browser back/forward/reload navigation history service (Phase 03, Part 3.4)."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from jarvis_lite.tools.browser_control.errors import BrowserError
from jarvis_lite.tools.browser_control.models import (
    BrowserSessionStatus,
    BrowserVerificationLevel,
)
from jarvis_lite.tools.browser_control.tabs.models import (
    HistoryDirection,
    HistoryNavigationResult,
    TabOperationStatus,
)
from jarvis_lite.tools.browser_control.tabs.verification import verify_history_transition

if TYPE_CHECKING:
    from jarvis_lite.tools.browser import BrowserToolService


class BrowserHistoryService:
    """Executes safe session-scoped back, forward, and reload navigations."""

    def __init__(self, browser_service: BrowserToolService, logger: logging.Logger | None = None) -> None:
        self._browser = browser_service
        self._logger = logger or logging.getLogger("jarvis_lite.browser.history")

    def _navigate_history(
        self,
        *,
        direction: HistoryDirection,
        page_id: str | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> HistoryNavigationResult:
        t0 = time.perf_counter()
        cfg = self._browser._get_config()
        enabled, disabled_msg = self._browser._is_browser_enabled(cfg)
        if not enabled:
            return HistoryNavigationResult(
                status=TabOperationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                direction=direction,
                session_id=None,
                page_id=page_id,
                previous_url=None,
                current_url=None,
                current_title=None,
                previous_generation=0,
                current_generation=0,
                navigated=False,
                error_code="BROWSER_FEATURE_DISABLED",
                message=disabled_msg or "Browser automation is disabled.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        bt = getattr(cfg, "browser_tabs", None)
        if bt is not None and not bt.enabled:
            return HistoryNavigationResult(
                status=TabOperationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                direction=direction,
                session_id=None,
                page_id=page_id,
                previous_url=None,
                current_url=None,
                current_title=None,
                previous_generation=0,
                current_generation=0,
                navigated=False,
                error_code="TAB_OPERATION_DISABLED",
                message="Browser tab & history operations are disabled in '[browser_tabs]'.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        with self._browser._sessions.lock:
            snap = self._browser.status()
            if snap.status != BrowserSessionStatus.RUNNING:
                code = (
                    "BROWSER_SESSION_DISCONNECTED"
                    if snap.status == BrowserSessionStatus.DISCONNECTED
                    else "BROWSER_SESSION_NOT_ACTIVE"
                )
                return HistoryNavigationResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    direction=direction,
                    session_id=snap.session_id,
                    page_id=page_id or snap.active_page_id,
                    previous_url=snap.current_url,
                    current_url=snap.current_url,
                    current_title=snap.current_title,
                    previous_generation=self._browser._sessions.get_navigation_generation(),
                    current_generation=self._browser._sessions.get_navigation_generation(),
                    navigated=False,
                    error_code=code,
                    message="No active managed browser session; launch the browser first.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            backend = self._browser._sessions.get_active_backend()
            if backend is None or not hasattr(backend, "history_navigate"):
                return HistoryNavigationResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    direction=direction,
                    session_id=snap.session_id,
                    page_id=page_id or snap.active_page_id,
                    previous_url=snap.current_url,
                    current_url=snap.current_url,
                    current_title=snap.current_title,
                    previous_generation=self._browser._sessions.get_navigation_generation(),
                    current_generation=self._browser._sessions.get_navigation_generation(),
                    navigated=False,
                    error_code="HISTORY_NAVIGATION_FAILED",
                    message="Active browser backend does not support history navigation.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if dry_run:
                return HistoryNavigationResult(
                    status=TabOperationStatus.DRY_RUN,
                    verification_level=BrowserVerificationLevel.VERIFIED,
                    direction=direction,
                    session_id=snap.session_id,
                    page_id=page_id or snap.active_page_id,
                    previous_url=snap.current_url,
                    current_url=snap.current_url,
                    current_title=snap.current_title,
                    previous_generation=self._browser._sessions.get_navigation_generation(),
                    current_generation=self._browser._sessions.get_navigation_generation(),
                    navigated=False,
                    message=f"Dry-run: would navigate browser history '{direction.value}'.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            timeout_ms = int(getattr(bt, "navigation_history_timeout_seconds", 15)) * 1000 if bt else 15000
            try:
                out = backend.history_navigate(
                    direction=direction.value,
                    page_id=page_id,
                    timeout_ms=timeout_ms,
                    allow_local_network=bool(getattr(cfg.browser, "allow_local_network_targets", False)),
                    allow_test_fixture_loopback=self._browser._allow_test_fixture_loopback,
                    cancellation_token=cancellation_token,
                )
            except BrowserError as exc:
                status = (
                    TabOperationStatus.CANCELLED
                    if exc.error_code == "BROWSER_CANCELLED"
                    else (
                        TabOperationStatus.BLOCKED
                        if "BLOCKED" in (exc.error_code or "")
                        else (
                            TabOperationStatus.TIMEOUT
                            if exc.error_code == "BROWSER_NAVIGATION_TIMEOUT"
                            else TabOperationStatus.FAILED
                        )
                    )
                )
                return HistoryNavigationResult(
                    status=status,
                    verification_level=BrowserVerificationLevel.FAILED,
                    direction=direction,
                    session_id=snap.session_id,
                    page_id=page_id or snap.active_page_id,
                    previous_url=snap.current_url,
                    current_url=snap.current_url,
                    current_title=snap.current_title,
                    previous_generation=self._browser._sessions.get_navigation_generation(),
                    current_generation=self._browser._sessions.get_navigation_generation(),
                    navigated=False,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            verified_ok, vlevel, verify_msg = verify_history_transition(
                direction=direction,
                previous_url=out.previous_url,
                current_url=out.current_url,
                previous_generation=out.previous_generation,
                current_generation=out.current_generation,
                navigated=out.navigated,
            )
            if not out.navigated and direction in {HistoryDirection.BACK, HistoryDirection.FORWARD}:
                err_code = (
                    "HISTORY_CANNOT_GO_BACK"
                    if direction == HistoryDirection.BACK
                    else "HISTORY_CANNOT_GO_FORWARD"
                )
                return HistoryNavigationResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    direction=direction,
                    session_id=snap.session_id,
                    page_id=out.page_id,
                    previous_url=out.previous_url,
                    current_url=out.current_url,
                    current_title=out.current_title,
                    previous_generation=out.previous_generation,
                    current_generation=out.current_generation,
                    navigated=False,
                    http_status=out.http_status,
                    error_code=err_code,
                    message=verify_msg,
                    warnings=out.warnings,
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            self._browser._sessions.update_page_state(
                page_id=out.page_id,
                url=out.current_url,
                title=out.current_title,
                bump_generation=True,
            )
            if hasattr(backend, "list_tabs"):
                try:
                    t_out = backend.list_tabs()
                    self._browser._sessions.sync_tabs(tabs=t_out.tabs, active_page_id=t_out.active_page_id)
                except BrowserError:
                    pass

            return HistoryNavigationResult(
                status=TabOperationStatus.SUCCESS if verified_ok else TabOperationStatus.FAILED,
                verification_level=vlevel,
                direction=direction,
                session_id=snap.session_id,
                page_id=out.page_id,
                previous_url=out.previous_url,
                current_url=out.current_url,
                current_title=out.current_title,
                previous_generation=out.previous_generation,
                current_generation=out.current_generation,
                navigated=out.navigated,
                http_status=out.http_status,
                error_code=None if verified_ok else "HISTORY_NAVIGATION_FAILED",
                message=verify_msg,
                warnings=out.warnings,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

    def back(
        self,
        *,
        page_id: str | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> HistoryNavigationResult:
        return self._navigate_history(
            direction=HistoryDirection.BACK,
            page_id=page_id,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def forward(
        self,
        *,
        page_id: str | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> HistoryNavigationResult:
        return self._navigate_history(
            direction=HistoryDirection.FORWARD,
            page_id=page_id,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def reload(
        self,
        *,
        page_id: str | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> HistoryNavigationResult:
        return self._navigate_history(
            direction=HistoryDirection.RELOAD,
            page_id=page_id,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )
