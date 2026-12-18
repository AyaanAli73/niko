"""Managed browser tab lifecycle service (Phase 03, Part 3.4)."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from jarvis_lite.tools.browser_control.backend import BackendTabRecord
from jarvis_lite.tools.browser_control.errors import BrowserError
from jarvis_lite.tools.browser_control.models import (
    BrowserNavigationStatus,
    BrowserSessionStatus,
    BrowserVerificationLevel,
)
from jarvis_lite.tools.browser_control.tabs.errors import TabError
from jarvis_lite.tools.browser_control.tabs.models import (
    BrowserTabInfo,
    TabActionResult,
    TabLifecycleState,
    TabOperationStatus,
)
from jarvis_lite.tools.browser_control.tabs.tab_selector import (
    resolve_relative_tab,
    resolve_tab_target,
)
from jarvis_lite.tools.browser_control.tabs.verification import (
    verify_tab_closed,
    verify_tab_selected,
)

if TYPE_CHECKING:
    from jarvis_lite.tools.browser import BrowserToolService


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_host(url: str | None) -> str | None:
    if not url:
        return None
    try:
        return (urlsplit(url).hostname or "").lower() or None
    except ValueError:
        return None


def _convert_records(records: tuple[BackendTabRecord, ...]) -> tuple[BrowserTabInfo, ...]:
    now = _now_iso()
    out: list[BrowserTabInfo] = []
    for rec in records:
        if rec.is_closed:
            lstate = TabLifecycleState.CLOSED
        elif rec.is_active:
            lstate = TabLifecycleState.ACTIVE
        elif rec.is_popup:
            lstate = TabLifecycleState.POPUP_MANAGED
        else:
            lstate = TabLifecycleState.OPEN_INACTIVE
        out.append(
            BrowserTabInfo(
                page_id=rec.page_id,
                index=rec.index,
                url=rec.url,
                title=rec.title,
                url_host=_safe_host(rec.url),
                is_active=rec.is_active,
                is_closed=rec.is_closed,
                lifecycle_state=lstate,
                navigation_generation=rec.navigation_generation,
                opener_page_id=rec.opener_page_id,
                is_popup=rec.is_popup,
                observed_at=now,
            )
        )
    return tuple(out)


class BrowserTabService:
    """Coordinates JARVIS-managed tabs inside the single BrowserSessionManager."""

    def __init__(self, browser_service: BrowserToolService, logger: logging.Logger | None = None) -> None:
        self._browser = browser_service
        self._logger = logger or logging.getLogger("jarvis_lite.browser.tabs")

    def _require_enabled(self, operation: str, cfg: Any) -> TabActionResult | None:
        enabled, msg = self._browser._is_browser_enabled(cfg)
        if not enabled:
            return TabActionResult(
                status=TabOperationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                operation=operation,
                session_id=None,
                active_page_id=None,
                target_page_id=None,
                tab_count=0,
                error_code="BROWSER_FEATURE_DISABLED",
                message=msg or "Browser automation is disabled.",
            )
        bt = getattr(cfg, "browser_tabs", None)
        if bt is not None and not bt.enabled:
            return TabActionResult(
                status=TabOperationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                operation=operation,
                session_id=None,
                active_page_id=None,
                target_page_id=None,
                tab_count=0,
                error_code="TAB_OPERATION_DISABLED",
                message="Managed tab management is disabled in '[browser_tabs]'.",
            )
        return None

    def _require_running_backend(self, operation: str) -> tuple[Any | None, Any | None, TabActionResult | None]:
        snap = self._browser.status()
        if snap.status != BrowserSessionStatus.RUNNING:
            code = (
                "BROWSER_SESSION_DISCONNECTED"
                if snap.status == BrowserSessionStatus.DISCONNECTED
                else "BROWSER_SESSION_NOT_ACTIVE"
            )
            return (
                None,
                snap,
                TabActionResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation=operation,
                    session_id=snap.session_id,
                    active_page_id=snap.active_page_id,
                    target_page_id=None,
                    tab_count=0,
                    error_code=code,
                    message="No active managed browser session; launch the browser first.",
                ),
            )
        backend = self._browser._sessions.get_active_backend()
        if backend is None or not hasattr(backend, "list_tabs"):
            return (
                None,
                snap,
                TabActionResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation=operation,
                    session_id=snap.session_id,
                    active_page_id=snap.active_page_id,
                    target_page_id=None,
                    tab_count=0,
                    error_code="TAB_OPERATION_DISABLED",
                    message="Active browser backend does not support multi-tab management.",
                ),
            )
        return backend, snap, None

    def _sync_and_read(self, backend: Any) -> tuple[str | None, tuple[BrowserTabInfo, ...], tuple[str, ...]]:
        out = backend.list_tabs()
        self._browser._sessions.sync_tabs(tabs=out.tabs, active_page_id=out.active_page_id)
        return out.active_page_id, _convert_records(out.tabs), out.warnings

    def list_tabs(self) -> TabActionResult:
        t0 = time.perf_counter()
        cfg = self._browser._get_config()
        blocked = self._require_enabled("tabs.list", cfg)
        if blocked is not None:
            return blocked

        with self._browser._sessions.lock:
            backend, snap, err = self._require_running_backend("tabs.list")
            if err is not None:
                return err
            try:
                active_pid, tabs, warnings = self._sync_and_read(backend)
            except BrowserError as exc:
                return TabActionResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.list",
                    session_id=snap.session_id,
                    active_page_id=snap.active_page_id,
                    target_page_id=None,
                    tab_count=0,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            return TabActionResult(
                status=TabOperationStatus.SUCCESS,
                verification_level=BrowserVerificationLevel.VERIFIED,
                operation="tabs.list",
                session_id=snap.session_id,
                active_page_id=active_pid,
                target_page_id=active_pid,
                tab_count=len(tabs),
                tabs=tabs,
                selected_tab=next((t for t in tabs if t.is_active), None),
                warnings=warnings,
                message=f"Listed {len(tabs)} open managed tab(s); active={active_pid}.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

    def new_tab(
        self,
        *,
        target: str | None = None,
        select: bool = True,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> TabActionResult:
        t0 = time.perf_counter()
        cfg = self._browser._get_config()
        blocked = self._require_enabled("tabs.new", cfg)
        if blocked is not None:
            return blocked
        bt = cfg.browser_tabs
        if not bt.allow_new_tab:
            return TabActionResult(
                status=TabOperationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                operation="tabs.new",
                session_id=None,
                active_page_id=None,
                target_page_id=None,
                tab_count=0,
                error_code="TAB_OPERATION_DISABLED",
                message="Creating new tabs is disabled in '[browser_tabs]'.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        norm_url: str | None = None
        if target and target.strip():
            norm_url, nav_err, _is_local = self._browser._validate_target(target.strip(), cfg)
            if nav_err is not None or not norm_url:
                return TabActionResult(
                    status=TabOperationStatus.BLOCKED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.new",
                    session_id=None,
                    active_page_id=None,
                    target_page_id=None,
                    tab_count=0,
                    error_code=nav_err.error_code if nav_err else "BROWSER_INVALID_URL",
                    message=nav_err.message if nav_err else "Invalid tab target URL.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

        with self._browser._sessions.lock:
            backend, snap, err = self._require_running_backend("tabs.new")
            if err is not None:
                return err
            try:
                active_pid, current_tabs, list_warn = self._sync_and_read(backend)
            except BrowserError as exc:
                return TabActionResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.new",
                    session_id=snap.session_id,
                    active_page_id=snap.active_page_id,
                    target_page_id=None,
                    tab_count=0,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if len(current_tabs) >= bt.max_managed_tabs:
                return TabActionResult(
                    status=TabOperationStatus.BLOCKED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.new",
                    session_id=snap.session_id,
                    active_page_id=active_pid,
                    target_page_id=None,
                    tab_count=len(current_tabs),
                    tabs=current_tabs,
                    error_code="TAB_LIMIT_REACHED",
                    message=f"Managed tab cap ({bt.max_managed_tabs}) reached; close a tab before opening another.",
                    warnings=list_warn,
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if dry_run:
                return TabActionResult(
                    status=TabOperationStatus.DRY_RUN,
                    verification_level=BrowserVerificationLevel.VERIFIED,
                    operation="tabs.new",
                    session_id=snap.session_id,
                    active_page_id=active_pid,
                    target_page_id=None,
                    tab_count=len(current_tabs),
                    tabs=current_tabs,
                    message=f"Dry-run: would open new managed tab ({norm_url or 'about:blank'}).",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            timeout_ms = int(getattr(cfg.browser, "navigation_timeout_seconds", 30)) * 1000
            try:
                out = backend.new_tab(
                    url=norm_url,
                    select=select,
                    max_tabs=bt.max_managed_tabs,
                    timeout_ms=timeout_ms,
                    allow_local_network=bool(getattr(cfg.browser, "allow_local_network_targets", False)),
                    allow_test_fixture_loopback=self._browser._allow_test_fixture_loopback,
                    cancellation_token=cancellation_token,
                )
            except BrowserError as exc:
                status = (
                    TabOperationStatus.CANCELLED
                    if exc.error_code == "BROWSER_CANCELLED"
                    else (TabOperationStatus.TIMEOUT if exc.error_code == "BROWSER_NAVIGATION_TIMEOUT" else TabOperationStatus.FAILED)
                )
                return TabActionResult(
                    status=status,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.new",
                    session_id=snap.session_id,
                    active_page_id=active_pid,
                    target_page_id=None,
                    tab_count=len(current_tabs),
                    tabs=current_tabs,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            self._browser._sessions.sync_tabs(tabs=out.tabs, active_page_id=out.active_page_id)
            tabs = _convert_records(out.tabs)
            created_tab = next((t for t in tabs if t.page_id == out.target_page_id), None)
            return TabActionResult(
                status=TabOperationStatus.SUCCESS,
                verification_level=BrowserVerificationLevel.VERIFIED,
                operation="tabs.new",
                session_id=snap.session_id,
                active_page_id=out.active_page_id,
                target_page_id=out.target_page_id,
                tab_count=len(tabs),
                tabs=tabs,
                selected_tab=created_tab,
                warnings=out.warnings,
                message=f"Opened managed tab {out.target_page_id} (total={len(tabs)}).",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

    def select_tab(
        self,
        *,
        page_id: str | None = None,
        index: int | None = None,
        title: str | None = None,
        host: str | None = None,
        expected_generation: int | None = None,
        dry_run: bool = False,
    ) -> TabActionResult:
        t0 = time.perf_counter()
        cfg = self._browser._get_config()
        blocked = self._require_enabled("tabs.select", cfg)
        if blocked is not None:
            return blocked

        with self._browser._sessions.lock:
            backend, snap, err = self._require_running_backend("tabs.select")
            if err is not None:
                return err
            try:
                active_pid, tabs, warnings = self._sync_and_read(backend)
                chosen = resolve_tab_target(
                    tabs,
                    page_id=page_id,
                    index=index,
                    title=title,
                    host=host,
                    expected_generation=expected_generation,
                )
            except (TabError, BrowserError) as exc:
                return TabActionResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.select",
                    session_id=snap.session_id,
                    active_page_id=snap.active_page_id,
                    target_page_id=page_id,
                    tab_count=snap.page_count,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if dry_run:
                return TabActionResult(
                    status=TabOperationStatus.DRY_RUN,
                    verification_level=BrowserVerificationLevel.VERIFIED,
                    operation="tabs.select",
                    session_id=snap.session_id,
                    active_page_id=active_pid,
                    target_page_id=chosen.page_id,
                    tab_count=len(tabs),
                    tabs=tabs,
                    selected_tab=chosen,
                    warnings=warnings,
                    message=f"Dry-run: would select tab #{chosen.index} ({chosen.page_id}).",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            try:
                out = backend.select_tab(page_id=chosen.page_id)
            except BrowserError as exc:
                return TabActionResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.select",
                    session_id=snap.session_id,
                    active_page_id=active_pid,
                    target_page_id=chosen.page_id,
                    tab_count=len(tabs),
                    tabs=tabs,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            self._browser._sessions.sync_tabs(tabs=out.tabs, active_page_id=out.active_page_id)
            updated_tabs = _convert_records(out.tabs)
            ok, vlevel, verified_tab = verify_tab_selected(updated_tabs, expected_page_id=chosen.page_id)
            return TabActionResult(
                status=TabOperationStatus.SUCCESS if ok else TabOperationStatus.FAILED,
                verification_level=vlevel,
                operation="tabs.select",
                session_id=snap.session_id,
                active_page_id=out.active_page_id,
                target_page_id=chosen.page_id,
                tab_count=len(updated_tabs),
                tabs=updated_tabs,
                selected_tab=verified_tab,
                error_code=None if ok else "TAB_NOT_FOUND",
                message=(
                    f"Selected tab #{verified_tab.index} ({verified_tab.page_id}: {verified_tab.url_host or 'about:blank'})."
                    if ok and verified_tab
                    else f"Tab selection verification failed for '{chosen.page_id}'."
                ),
                warnings=warnings + out.warnings,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

    def _select_relative(self, *, offset: int, op_name: str, dry_run: bool = False) -> TabActionResult:
        t0 = time.perf_counter()
        cfg = self._browser._get_config()
        blocked = self._require_enabled(op_name, cfg)
        if blocked is not None:
            return blocked

        with self._browser._sessions.lock:
            backend, snap, err = self._require_running_backend(op_name)
            if err is not None:
                return err
            try:
                active_pid, tabs, _warnings = self._sync_and_read(backend)
                target = resolve_relative_tab(tabs, active_page_id=active_pid, offset=offset)
            except (TabError, BrowserError) as exc:
                return TabActionResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation=op_name,
                    session_id=snap.session_id,
                    active_page_id=snap.active_page_id,
                    target_page_id=None,
                    tab_count=snap.page_count,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            res = self.select_tab(page_id=target.page_id, dry_run=dry_run)
            return TabActionResult(
                status=res.status,
                verification_level=res.verification_level,
                operation=op_name,
                session_id=res.session_id,
                active_page_id=res.active_page_id,
                target_page_id=res.target_page_id,
                tab_count=res.tab_count,
                tabs=res.tabs,
                selected_tab=res.selected_tab,
                error_code=res.error_code,
                message=res.message,
                warnings=res.warnings,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

    def next_tab(self, *, dry_run: bool = False) -> TabActionResult:
        return self._select_relative(offset=1, op_name="tabs.next", dry_run=dry_run)

    def previous_tab(self, *, dry_run: bool = False) -> TabActionResult:
        return self._select_relative(offset=-1, op_name="tabs.previous", dry_run=dry_run)

    def close_tab(
        self,
        *,
        page_id: str | None = None,
        index: int | None = None,
        title: str | None = None,
        host: str | None = None,
        confirmed: bool = False,
        dry_run: bool = False,
    ) -> TabActionResult:
        t0 = time.perf_counter()
        cfg = self._browser._get_config()
        blocked = self._require_enabled("tabs.close", cfg)
        if blocked is not None:
            return blocked
        bt = cfg.browser_tabs
        if not bt.allow_tab_close:
            return TabActionResult(
                status=TabOperationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                operation="tabs.close",
                session_id=None,
                active_page_id=None,
                target_page_id=None,
                tab_count=0,
                error_code="TAB_OPERATION_DISABLED",
                message="Closing managed tabs is disabled in '[browser_tabs]'.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        with self._browser._sessions.lock:
            backend, snap, err = self._require_running_backend("tabs.close")
            if err is not None:
                return err
            try:
                active_pid, tabs, warnings = self._sync_and_read(backend)
                if page_id is None and index is None and title is None and host is None:
                    chosen = resolve_tab_target(tabs, page_id=active_pid)
                else:
                    chosen = resolve_tab_target(tabs, page_id=page_id, index=index, title=title, host=host)
            except (TabError, BrowserError) as exc:
                return TabActionResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.close",
                    session_id=snap.session_id,
                    active_page_id=snap.active_page_id,
                    target_page_id=page_id,
                    tab_count=snap.page_count,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if len(tabs) <= 1 and not bt.allow_close_last_tab:
                return TabActionResult(
                    status=TabOperationStatus.BLOCKED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.close",
                    session_id=snap.session_id,
                    active_page_id=active_pid,
                    target_page_id=chosen.page_id,
                    tab_count=len(tabs),
                    tabs=tabs,
                    error_code="TAB_OPERATION_DISABLED",
                    message="Cannot close the last remaining managed tab; use 'close browser' instead.",
                    warnings=warnings,
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if dry_run:
                return TabActionResult(
                    status=TabOperationStatus.DRY_RUN,
                    verification_level=BrowserVerificationLevel.VERIFIED,
                    operation="tabs.close",
                    session_id=snap.session_id,
                    active_page_id=active_pid,
                    target_page_id=chosen.page_id,
                    tab_count=len(tabs),
                    tabs=tabs,
                    selected_tab=chosen,
                    requires_confirmation=bool(bt.require_close_confirmation and not confirmed),
                    message=f"Dry-run: would close tab #{chosen.index} ({chosen.page_id}).",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if bt.require_close_confirmation and not confirmed:
                label = chosen.title or chosen.url_host or chosen.page_id
                return TabActionResult(
                    status=TabOperationStatus.CONFIRMATION_REQUIRED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.close",
                    session_id=snap.session_id,
                    active_page_id=active_pid,
                    target_page_id=chosen.page_id,
                    tab_count=len(tabs),
                    tabs=tabs,
                    selected_tab=chosen,
                    requires_confirmation=True,
                    error_code="TAB_CLOSE_REQUIRES_CONFIRMATION",
                    message=f"Confirm closing managed tab #{chosen.index} ({chosen.page_id}: {label}) before proceeding.",
                    warnings=warnings,
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            try:
                out = backend.close_tab(page_id=chosen.page_id, allow_close_last=bt.allow_close_last_tab)
            except BrowserError as exc:
                return TabActionResult(
                    status=TabOperationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    operation="tabs.close",
                    session_id=snap.session_id,
                    active_page_id=active_pid,
                    target_page_id=chosen.page_id,
                    tab_count=len(tabs),
                    tabs=tabs,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            self._browser._sessions.sync_tabs(tabs=out.tabs, active_page_id=out.active_page_id)
            updated_tabs = _convert_records(out.tabs)
            closed_ok, vlevel = verify_tab_closed(updated_tabs, closed_page_id=chosen.page_id)
            return TabActionResult(
                status=TabOperationStatus.SUCCESS if closed_ok else TabOperationStatus.FAILED,
                verification_level=vlevel,
                operation="tabs.close",
                session_id=snap.session_id,
                active_page_id=out.active_page_id,
                target_page_id=chosen.page_id,
                tab_count=len(updated_tabs),
                tabs=updated_tabs,
                selected_tab=next((t for t in updated_tabs if t.is_active), None),
                closed_page_id=chosen.page_id if closed_ok else None,
                error_code=None if closed_ok else "BROWSER_CLEANUP_FAILED",
                message=(
                    f"Closed managed tab {chosen.page_id}; active tab is now {out.active_page_id} ({len(updated_tabs)} remaining)."
                    if closed_ok
                    else f"Failed verifying closure of tab {chosen.page_id}."
                ),
                warnings=warnings + out.warnings,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )


def _dummy_unused_import_guard() -> type[BrowserNavigationStatus]:
    return BrowserNavigationStatus
