"""Unified facade for managed Playwright browser automation and safe URL navigation."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager, take_resource_snapshot
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.browser_control.backend import BrowserBackend
from jarvis_lite.tools.browser_control.discovery import (
    discover_browser_backends,
    is_playwright_available,
    select_managed_backend,
)
from jarvis_lite.tools.browser_control.dom.dom_service import BrowserDomService
from jarvis_lite.tools.browser_control.dom.models import (
    DomExtractionResult,
    VideoResultActionResult,
)
from jarvis_lite.tools.browser_control.errors import (
    BrowserBlockedTargetError,
    BrowserError,
    BrowserInvalidUrlError,
    BrowserNavigationError,
    BrowserProfileError,
    BrowserSessionError,
)
from jarvis_lite.tools.browser_control.media.media_service import BrowserMediaService
from jarvis_lite.tools.browser_control.media.models import MediaActionResult
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendInfo,
    BrowserBackendType,
    BrowserCloseResult,
    BrowserLaunchResult,
    BrowserMode,
    BrowserNavigationResult,
    BrowserNavigationStatus,
    BrowserPageInfo,
    BrowserProfileMode,
    BrowserSession,
    BrowserSessionStatus,
    BrowserVerificationLevel,
)
from jarvis_lite.tools.browser_control.playwright_backend import PlaywrightBrowserBackend
from jarvis_lite.tools.browser_control.profile_manager import BrowserProfileManager
from jarvis_lite.tools.browser_control.reliability.failure_classifier import classify_failure
from jarvis_lite.tools.browser_control.reliability.models import (
    NetworkObservation,
    OperationStage,
)
from jarvis_lite.tools.browser_control.reliability.recovery_policy import (
    evaluate_recovery_policy,
)
from jarvis_lite.tools.browser_control.reliability.session_recovery import (
    BrowserReliabilityCoordinator,
)
from jarvis_lite.tools.browser_control.session_manager import BrowserSessionManager
from jarvis_lite.tools.browser_control.tabs.models import (
    HistoryNavigationResult,
    TabActionResult,
)
from jarvis_lite.tools.browser_control.tabs.navigation_history import BrowserHistoryService
from jarvis_lite.tools.browser_control.tabs.tab_manager import BrowserTabService
from jarvis_lite.tools.browser_control.url_validator import validate_navigation_target
from jarvis_lite.tools.browser_control.webbrowser_backend import WebBrowserFallbackBackend

ESTIMATED_BROWSER_RAM_MB = 250.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_cancelled(token: Any) -> bool:
    if token is None:
        return False
    if hasattr(token, "is_cancelled"):
        return bool(token.is_cancelled())
    if hasattr(token, "is_set"):
        return bool(token.is_set())
    return False


class BrowserToolService:
    """Thread-safe facade coordinating discovery, isolated profiles, sessions, and navigation."""

    def __init__(
        self,
        *,
        project_root: Path | None = None,
        config_manager: ConfigurationManager | None = None,
        app_registry: ApplicationRegistry | None = None,
        resource_budget: ResourceBudgetManager | None = None,
        profile_manager: BrowserProfileManager | None = None,
        session_manager: BrowserSessionManager | None = None,
        backend_factory: Callable[[], BrowserBackend] | None = None,
        webbrowser_backend: WebBrowserFallbackBackend | None = None,
        logger: logging.Logger | None = None,
        allow_test_fixture_loopback: bool = False,
    ) -> None:
        self._root = (project_root or resolve_project_root()).resolve()
        self._cfg_mgr = config_manager
        self._app_registry = app_registry
        self._budget = resource_budget
        self._profile_manager = profile_manager
        self._sessions = session_manager or BrowserSessionManager()
        self._backend_factory = backend_factory or PlaywrightBrowserBackend
        self._webbrowser = webbrowser_backend or WebBrowserFallbackBackend()
        self._logger = logger or logging.getLogger("jarvis_lite.browser")
        self._allow_test_fixture_loopback = allow_test_fixture_loopback
        self._tabs_service: BrowserTabService | None = None
        self._history_service: BrowserHistoryService | None = None
        self._browser_media_service: BrowserMediaService | None = None
        self._dom_service: BrowserDomService | None = None
        self._reliability: BrowserReliabilityCoordinator | None = None

    @property
    def tabs(self) -> BrowserTabService:
        if self._tabs_service is None:
            self._tabs_service = BrowserTabService(self, logger=self._logger)
        return self._tabs_service

    @property
    def history(self) -> BrowserHistoryService:
        if self._history_service is None:
            self._history_service = BrowserHistoryService(self, logger=self._logger)
        return self._history_service

    @property
    def browser_media(self) -> BrowserMediaService:
        if self._browser_media_service is None:
            self._browser_media_service = BrowserMediaService(self, logger=self._logger)
        return self._browser_media_service

    @property
    def dom(self) -> BrowserDomService:
        if self._dom_service is None:
            self._dom_service = BrowserDomService(self, logger=self._logger)
        return self._dom_service

    @property
    def reliability(self) -> BrowserReliabilityCoordinator:
        if self._reliability is None:
            self._reliability = BrowserReliabilityCoordinator(logger=self._logger)
        return self._reliability

    def _get_config(self) -> Any:
        if self._cfg_mgr is not None:
            try:
                return self._cfg_mgr.get_config()
            except Exception:  # noqa: BLE001
                return self._cfg_mgr.load().config
        mgr = ConfigurationManager(project_root=self._root)
        self._cfg_mgr = mgr
        return mgr.load().config

    def _get_budget(self, cfg: Any) -> ResourceBudgetManager:
        if self._budget is None:
            self._budget = ResourceBudgetManager(cfg.performance)
        return self._budget

    def _get_profile_manager(self, cfg: Any) -> BrowserProfileManager:
        if self._profile_manager is not None:
            return self._profile_manager
        prof_dir = getattr(cfg.browser, "profile_directory", "data/browser/profiles")
        self._profile_manager = BrowserProfileManager(self._root, profile_directory=prof_dir)
        return self._profile_manager

    def _is_browser_enabled(self, cfg: Any) -> tuple[bool, str | None]:
        if not cfg.automation.enabled:
            return False, "Master automation flag '[automation].enabled' is false."
        if not getattr(cfg.automation, "browser_enabled", True):
            return False, "Browser automation flag '[automation].browser_enabled' is false."
        if not cfg.browser.enabled:
            return False, "Browser automation '[browser].enabled' is false in configuration."
        return True, None

    def list_backends(self) -> list[BrowserBackendInfo]:
        """Discover available Windows browsers and Playwright support without launching anything."""
        cfg = self._get_config()
        return discover_browser_backends(
            preferred_browser=cfg.browser.preferred_browser,
            allow_edge_fallback=getattr(cfg.browser, "allow_edge_fallback", True),
            app_registry=self._app_registry,
        )

    def status(self) -> BrowserSession:
        """Return the current managed browser session snapshot (checking external disconnects cleanly)."""
        with self._sessions.lock:
            snap = self._sessions.get_snapshot()
            if snap.status == BrowserSessionStatus.RUNNING:
                if self._sessions.check_liveness():
                    backend = self._sessions.get_active_backend()
                    if backend is not None:
                        try:
                            info = backend.get_page_info()
                            self._sessions.update_page_state(
                                page_id=info.page_id,
                                url=info.url,
                                title=info.title,
                            )
                        except BrowserError:
                            self._cleanup_disconnected_session()
                else:
                    self._cleanup_disconnected_session()
            return self._sessions.get_snapshot()

    def _cleanup_disconnected_session(self) -> None:
        backend, profile, _sid = self._sessions.mark_closing()
        if backend is not None:
            try:
                backend.close()
            except Exception:  # noqa: BLE001
                pass
        if profile is not None:
            try:
                cfg = self._get_config()
                self._get_profile_manager(cfg).release_profile(profile)
            except Exception:  # noqa: BLE001
                pass
        self._sessions._status = BrowserSessionStatus.DISCONNECTED  # preserve DISCONNECTED semantics
        self._sessions._backend = None
        self._sessions._profile_spec = None
        self._sessions._browser_pid = None

    def launch(
        self,
        *,
        browser: str | None = None,
        profile_mode: str | None = None,
        headless: bool | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> BrowserLaunchResult:
        """Launch a dedicated JARVIS-managed browser via Playwright, or reuse an active session."""
        t0 = time.perf_counter()
        cfg = self._get_config()
        enabled, disabled_msg = self._is_browser_enabled(cfg)
        if not enabled:
            return BrowserLaunchResult(
                status=BrowserNavigationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.MANAGED,
                backend=None,
                session_id=None,
                channel=None,
                executable_path=None,
                profile_mode=None,
                profile_dir=None,
                ephemeral=True,
                browser_pid=None,
                error_code="BROWSER_FEATURE_DISABLED",
                message=disabled_msg or "Browser automation is disabled.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if _is_cancelled(cancellation_token):
            return BrowserLaunchResult(
                status=BrowserNavigationStatus.CANCELLED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.MANAGED,
                backend=None,
                session_id=None,
                channel=None,
                executable_path=None,
                profile_mode=None,
                profile_dir=None,
                ephemeral=True,
                browser_pid=None,
                error_code="BROWSER_CANCELLED",
                message="Browser launch cancelled before execution.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        resolved_prof_mode = BrowserProfileMode(
            str(
                profile_mode
                or (
                    "ephemeral"
                    if getattr(cfg.browser, "ephemeral_profile", True)
                    else getattr(cfg.browser, "profile_mode", "ephemeral")
                )
            )
            .strip()
            .lower()
        )
        resolved_headless = bool(
            headless if headless is not None else getattr(cfg.browser, "headless_default", False)
        )
        if resolved_headless and not getattr(cfg.browser, "allow_headless", True):
            return BrowserLaunchResult(
                status=BrowserNavigationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.MANAGED,
                backend=None,
                session_id=None,
                channel=None,
                executable_path=None,
                profile_mode=resolved_prof_mode,
                profile_dir=None,
                ephemeral=(resolved_prof_mode == BrowserProfileMode.EPHEMERAL),
                browser_pid=None,
                error_code="BROWSER_LAUNCH_FAILED",
                message="Headless browser mode is disabled in configuration.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        with self._sessions.lock:
            current = self.status()
            if current.status == BrowserSessionStatus.RUNNING:
                req_norm = (browser or "").strip().lower()
                matches_req = (
                    not req_norm
                    or req_norm == "auto"
                    or req_norm in {(current.channel or "").lower(), (current.backend.value if current.backend else "").lower()}
                    or (req_norm in {"chrome", "google_chrome"} and current.channel == "chrome")
                    or (req_norm in {"edge", "msedge", "microsoft_edge"} and current.channel == "msedge")
                )
                if matches_req:
                    return BrowserLaunchResult(
                        status=BrowserNavigationStatus.SUCCESS,
                        verification_level=BrowserVerificationLevel.VERIFIED,
                        mode=BrowserMode.MANAGED,
                        backend=current.backend,
                        session_id=current.session_id,
                        channel=current.channel,
                        executable_path=current.executable_path,
                        profile_mode=current.profile_mode,
                        profile_dir=current.profile_dir,
                        ephemeral=current.ephemeral,
                        browser_pid=current.browser_pid,
                        reused_existing=True,
                        message=f"Reused active managed browser session '{current.session_id}' ({current.channel}).",
                        duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    )
                if dry_run:
                    return BrowserLaunchResult(
                        status=BrowserNavigationStatus.DRY_RUN,
                        verification_level=BrowserVerificationLevel.VERIFIED,
                        mode=BrowserMode.MANAGED,
                        backend=current.backend,
                        session_id=current.session_id,
                        channel=browser or cfg.browser.preferred_browser,
                        executable_path=current.executable_path,
                        profile_mode=resolved_prof_mode,
                        profile_dir=current.profile_dir,
                        ephemeral=(resolved_prof_mode == BrowserProfileMode.EPHEMERAL),
                        browser_pid=current.browser_pid,
                        message=f"Dry-run: would switch active session to requested browser '{browser}'.",
                        duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    )
                # Close previous browser before switching channels cleanly
                self.close()

            backend_info, err_code, err_msg = select_managed_backend(
                requested_browser=browser,
                preferred_browser=cfg.browser.preferred_browser,
                allow_edge_fallback=getattr(cfg.browser, "allow_edge_fallback", True),
                app_registry=self._app_registry,
            )
            if backend_info is None:
                return BrowserLaunchResult(
                    status=BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=None,
                    session_id=None,
                    channel=None,
                    executable_path=None,
                    profile_mode=resolved_prof_mode,
                    profile_dir=None,
                    ephemeral=(resolved_prof_mode == BrowserProfileMode.EPHEMERAL),
                    browser_pid=None,
                    error_code=err_code or "BROWSER_NOT_FOUND",
                    message=err_msg or "No supported managed browser found.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            # Evaluate Resource Budget before launching an extra Chromium process
            snap = take_resource_snapshot(self._root)
            decision = self._get_budget(cfg).evaluate_operation(
                "browser_automation",
                estimated_ram_mb=ESTIMATED_BROWSER_RAM_MB,
                snapshot=snap,
            )
            if decision.decision == "REJECTED":
                return BrowserLaunchResult(
                    status=BrowserNavigationStatus.BLOCKED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=None,
                    session_id=None,
                    channel=backend_info.channel,
                    executable_path=backend_info.executable_path,
                    profile_mode=resolved_prof_mode,
                    profile_dir=None,
                    ephemeral=(resolved_prof_mode == BrowserProfileMode.EPHEMERAL),
                    browser_pid=None,
                    error_code="RESOURCE_INSUFFICIENT",
                    message="; ".join(decision.reasons) or "Insufficient system resources for browser launch.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            btype = (
                BrowserBackendType.EDGE_PLAYWRIGHT
                if backend_info.browser_id == "microsoft_edge"
                else BrowserBackendType.CHROME_PLAYWRIGHT
            )

            try:
                pmgr = self._get_profile_manager(cfg)
            except BrowserProfileError as exc:
                return BrowserLaunchResult(
                    status=BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=btype,
                    session_id=None,
                    channel=backend_info.channel,
                    executable_path=backend_info.executable_path,
                    profile_mode=resolved_prof_mode,
                    profile_dir=None,
                    ephemeral=(resolved_prof_mode == BrowserProfileMode.EPHEMERAL),
                    browser_pid=None,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if dry_run:
                return BrowserLaunchResult(
                    status=BrowserNavigationStatus.DRY_RUN,
                    verification_level=BrowserVerificationLevel.VERIFIED,
                    mode=BrowserMode.MANAGED,
                    backend=btype,
                    session_id=None,
                    channel=backend_info.channel,
                    executable_path=backend_info.executable_path,
                    profile_mode=resolved_prof_mode,
                    profile_dir=str(pmgr.profiles_root),
                    ephemeral=(resolved_prof_mode == BrowserProfileMode.EPHEMERAL),
                    browser_pid=None,
                    warnings=tuple(decision.reasons) if decision.decision == "ALLOW_WITH_WARNING" else (),
                    message=(
                        f"Dry-run: would launch {backend_info.display_name} (channel={backend_info.channel}) "
                        f"with isolated {resolved_prof_mode.value} profile."
                    ),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            session_id = self._sessions.new_session_id()
            try:
                profile_spec = pmgr.prepare_profile(
                    mode=resolved_prof_mode,
                    browser_id=backend_info.browser_id,
                    session_id=session_id,
                )
            except BrowserProfileError as exc:
                return BrowserLaunchResult(
                    status=BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=btype,
                    session_id=None,
                    channel=backend_info.channel,
                    executable_path=backend_info.executable_path,
                    profile_mode=resolved_prof_mode,
                    profile_dir=None,
                    ephemeral=(resolved_prof_mode == BrowserProfileMode.EPHEMERAL),
                    browser_pid=None,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            self._sessions.begin_starting()
            backend = self._backend_factory()
            if hasattr(backend, "configure_tab_policy"):
                bt_cfg = getattr(cfg, "browser_tabs", None)
                backend.configure_tab_policy(
                    max_managed_tabs=int(getattr(bt_cfg, "max_managed_tabs", 4)) if bt_cfg else 4,
                    popup_policy=str(getattr(bt_cfg, "popup_policy", "validate_and_register")) if bt_cfg else "validate_and_register",
                    allow_local_network=bool(getattr(cfg.browser, "allow_local_network_targets", False)),
                    allow_test_fixture_loopback=self._allow_test_fixture_loopback,
                )
            launch_timeout_ms = int(getattr(cfg.browser, "launch_timeout_seconds", 15)) * 1000
            try:
                out = backend.launch(
                    session_id=session_id,
                    backend_info=backend_info,
                    profile_spec=profile_spec,
                    headless=resolved_headless,
                    launch_timeout_ms=launch_timeout_ms,
                )
            except BrowserError as exc:
                self._sessions.mark_failed()
                pmgr.release_profile(profile_spec)
                return BrowserLaunchResult(
                    status=BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=btype,
                    session_id=session_id,
                    channel=backend_info.channel,
                    executable_path=backend_info.executable_path,
                    profile_mode=resolved_prof_mode,
                    profile_dir=profile_spec.profile_dir,
                    ephemeral=profile_spec.ephemeral,
                    browser_pid=None,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            except Exception as exc:  # noqa: BLE001
                self._sessions.mark_failed()
                pmgr.release_profile(profile_spec)
                return BrowserLaunchResult(
                    status=BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=btype,
                    session_id=session_id,
                    channel=backend_info.channel,
                    executable_path=backend_info.executable_path,
                    profile_mode=resolved_prof_mode,
                    profile_dir=profile_spec.profile_dir,
                    ephemeral=profile_spec.ephemeral,
                    browser_pid=None,
                    error_code="BROWSER_LAUNCH_FAILED",
                    message=f"Unexpected error launching browser: {exc}",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if _is_cancelled(cancellation_token):
                backend.close()
                pmgr.release_profile(profile_spec)
                self._sessions.finish_closed()
                return BrowserLaunchResult(
                    status=BrowserNavigationStatus.CANCELLED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=btype,
                    session_id=session_id,
                    channel=backend_info.channel,
                    executable_path=backend_info.executable_path,
                    profile_mode=resolved_prof_mode,
                    profile_dir=profile_spec.profile_dir,
                    ephemeral=profile_spec.ephemeral,
                    browser_pid=None,
                    error_code="BROWSER_CANCELLED",
                    message="Browser launch cancelled immediately after startup; session closed.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            sess = self._sessions.register_running(
                backend=backend,
                launch_output=out,
                profile_spec=profile_spec,
                headless=resolved_headless,
            )
            self._logger.info(
                "browser_launched session=%s channel=%s profile_mode=%s pid=%s",
                sess.session_id,
                sess.channel,
                sess.profile_mode.value if sess.profile_mode else "ephemeral",
                sess.browser_pid,
            )
            warnings = (
                list(decision.reasons) if decision.decision == "ALLOW_WITH_WARNING" else []
            ) + list(out.warnings)
            return BrowserLaunchResult(
                status=BrowserNavigationStatus.SUCCESS,
                verification_level=BrowserVerificationLevel.VERIFIED,
                mode=BrowserMode.MANAGED,
                backend=sess.backend,
                session_id=sess.session_id,
                channel=sess.channel,
                executable_path=sess.executable_path,
                profile_mode=sess.profile_mode,
                profile_dir=sess.profile_dir,
                ephemeral=sess.ephemeral,
                browser_pid=sess.browser_pid,
                reused_existing=False,
                warnings=tuple(warnings),
                message=f"Launched managed {backend_info.display_name} session '{sess.session_id}' with isolated {resolved_prof_mode.value} profile.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

    def _validate_target(self, target: str, cfg: Any) -> tuple[str | None, BrowserNavigationResult | None, bool]:
        allow_local = bool(getattr(cfg.browser, "allow_local_network_targets", False))
        v = validate_navigation_target(
            target,
            allow_local_network=allow_local,
            allow_test_fixture_loopback=self._allow_test_fixture_loopback,
            allow_http=True,
        )
        if not v.valid or not v.normalized_url:
            return (
                None,
                BrowserNavigationResult(
                    status=BrowserNavigationStatus.BLOCKED
                    if v.error_code in {"BROWSER_BLOCKED_SCHEME", "BROWSER_BLOCKED_TARGET"}
                    else BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=None,
                    session_id=None,
                    page_id=None,
                    requested_input=target,
                    resolved_url=None,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code=v.error_code or "BROWSER_INVALID_URL",
                    message=v.message,
                ),
                False,
            )

        if not v.is_local and not cfg.browser.allow_internet:
            return (
                None,
                BrowserNavigationResult(
                    status=BrowserNavigationStatus.BLOCKED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=None,
                    session_id=None,
                    page_id=None,
                    requested_input=target,
                    resolved_url=v.normalized_url,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code="BROWSER_INTERNET_DISABLED",
                    message="External internet navigation is disabled by '[browser].allow_internet = false'.",
                ),
                False,
            )
        return v.normalized_url, None, v.is_local

    def open_external_url(
        self,
        target: str,
        *,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> BrowserNavigationResult:
        """Open a validated URL using the OS default browser (explicitly unverified)."""
        t0 = time.perf_counter()
        cfg = self._get_config()
        if not getattr(cfg.browser, "allow_webbrowser_fallback", True):
            return BrowserNavigationResult(
                status=BrowserNavigationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.NORMAL_DEFAULT,
                backend=BrowserBackendType.WEBBROWSER_FALLBACK,
                session_id=None,
                page_id=None,
                requested_input=target,
                resolved_url=None,
                final_url=None,
                page_title=None,
                http_status=None,
                redirected=False,
                error_code="BROWSER_FEATURE_DISABLED",
                message="Default browser URL opening is disabled in '[browser].allow_webbrowser_fallback'.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        if not cfg.automation.enabled or not cfg.browser.enabled:
            return BrowserNavigationResult(
                status=BrowserNavigationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.NORMAL_DEFAULT,
                backend=BrowserBackendType.WEBBROWSER_FALLBACK,
                session_id=None,
                page_id=None,
                requested_input=target,
                resolved_url=None,
                final_url=None,
                page_title=None,
                http_status=None,
                redirected=False,
                error_code="BROWSER_FEATURE_DISABLED",
                message="Browser feature is disabled in configuration.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if _is_cancelled(cancellation_token):
            return BrowserNavigationResult(
                status=BrowserNavigationStatus.CANCELLED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.NORMAL_DEFAULT,
                backend=BrowserBackendType.WEBBROWSER_FALLBACK,
                session_id=None,
                page_id=None,
                requested_input=target,
                resolved_url=None,
                final_url=None,
                page_title=None,
                http_status=None,
                redirected=False,
                error_code="BROWSER_CANCELLED",
                message="Default browser URL open cancelled before execution.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        norm_url, err_res, _is_local = self._validate_target(target, cfg)
        if err_res is not None or not norm_url:
            if err_res is not None:
                return BrowserNavigationResult(
                    status=err_res.status,
                    verification_level=err_res.verification_level,
                    mode=BrowserMode.NORMAL_DEFAULT,
                    backend=BrowserBackendType.WEBBROWSER_FALLBACK,
                    session_id=None,
                    page_id=None,
                    requested_input=target,
                    resolved_url=err_res.resolved_url,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code=err_res.error_code,
                    message=err_res.message,
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            raise BrowserInvalidUrlError("Invalid URL.")

        if dry_run:
            return BrowserNavigationResult(
                status=BrowserNavigationStatus.DRY_RUN,
                verification_level=BrowserVerificationLevel.REQUESTED_ONLY,
                mode=BrowserMode.NORMAL_DEFAULT,
                backend=BrowserBackendType.WEBBROWSER_FALLBACK,
                session_id=None,
                page_id=None,
                requested_input=target,
                resolved_url=norm_url,
                final_url=None,
                page_title=None,
                http_status=None,
                redirected=False,
                message=f"Dry-run: would ask OS default browser to open '{norm_url}' (unmanaged).",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        res = self._webbrowser.open_url(requested_input=target, validated_url=norm_url)
        self._logger.info("browser_external_open url=%s status=%s", norm_url, res.status.value)
        return res

    def open_url(
        self,
        target: str,
        *,
        mode: str = "managed",
        browser: str | None = None,
        headless: bool | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> BrowserNavigationResult:
        """Open a validated URL or curated website alias in managed mode (default) or normal browser mode."""
        norm_mode = str(mode or "managed").strip().lower()
        if norm_mode in {"default", "normal", "external"}:
            return self.open_external_url(
                target,
                dry_run=dry_run,
                cancellation_token=cancellation_token,
            )
        return self.navigate(
            target,
            browser=browser,
            auto_launch=True,
            headless=headless,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def navigate(
        self,
        target: str,
        *,
        browser: str | None = None,
        auto_launch: bool = True,
        headless: bool | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
        timeout_seconds: float | None = None,
    ) -> BrowserNavigationResult:
        """Navigate the managed Playwright browser session to a validated URL or curated alias."""
        t0 = time.perf_counter()
        cfg = self._get_config()
        enabled, disabled_msg = self._is_browser_enabled(cfg)
        if not enabled:
            return BrowserNavigationResult(
                status=BrowserNavigationStatus.BLOCKED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.MANAGED,
                backend=None,
                session_id=None,
                page_id=None,
                requested_input=target,
                resolved_url=None,
                final_url=None,
                page_title=None,
                http_status=None,
                redirected=False,
                error_code="BROWSER_FEATURE_DISABLED",
                message=disabled_msg or "Browser automation is disabled.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if _is_cancelled(cancellation_token):
            return BrowserNavigationResult(
                status=BrowserNavigationStatus.CANCELLED,
                verification_level=BrowserVerificationLevel.FAILED,
                mode=BrowserMode.MANAGED,
                backend=None,
                session_id=None,
                page_id=None,
                requested_input=target,
                resolved_url=None,
                final_url=None,
                page_title=None,
                http_status=None,
                redirected=False,
                error_code="BROWSER_CANCELLED",
                message="Navigation cancelled before execution.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        norm_url, err_res, _is_local = self._validate_target(target, cfg)
        if err_res is not None or not norm_url:
            if err_res is not None:
                return BrowserNavigationResult(
                    status=err_res.status,
                    verification_level=err_res.verification_level,
                    mode=err_res.mode,
                    backend=err_res.backend,
                    session_id=err_res.session_id,
                    page_id=err_res.page_id,
                    requested_input=target,
                    resolved_url=err_res.resolved_url,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code=err_res.error_code,
                    message=err_res.message,
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            raise BrowserInvalidUrlError("Invalid URL target.")

        if dry_run:
            snap = self.status()
            if snap.status != BrowserSessionStatus.RUNNING and auto_launch:
                binfo, bcode, bmsg = select_managed_backend(
                    requested_browser=browser,
                    preferred_browser=cfg.browser.preferred_browser,
                    allow_edge_fallback=getattr(cfg.browser, "allow_edge_fallback", True),
                    app_registry=self._app_registry,
                )
                if binfo is None:
                    return BrowserNavigationResult(
                        status=BrowserNavigationStatus.FAILED,
                        verification_level=BrowserVerificationLevel.FAILED,
                        mode=BrowserMode.MANAGED,
                        backend=None,
                        session_id=None,
                        page_id=None,
                        requested_input=target,
                        resolved_url=norm_url,
                        final_url=None,
                        page_title=None,
                        http_status=None,
                        redirected=False,
                        error_code=bcode or "BROWSER_NOT_FOUND",
                        message=bmsg or "No supported managed browser found.",
                        duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    )
            elif snap.status != BrowserSessionStatus.RUNNING and not auto_launch:
                return BrowserNavigationResult(
                    status=BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=None,
                    session_id=snap.session_id,
                    page_id=None,
                    requested_input=target,
                    resolved_url=norm_url,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code="BROWSER_SESSION_NOT_ACTIVE",
                    message="Dry-run: no active managed browser session to navigate.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            return BrowserNavigationResult(
                status=BrowserNavigationStatus.DRY_RUN,
                verification_level=BrowserVerificationLevel.VERIFIED,
                mode=BrowserMode.MANAGED,
                backend=snap.backend,
                session_id=snap.session_id,
                page_id=snap.active_page_id,
                requested_input=target,
                resolved_url=norm_url,
                final_url=None,
                page_title=None,
                http_status=None,
                redirected=False,
                message=f"Dry-run: would navigate managed browser to '{norm_url}'.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        with self._sessions.lock:
            snap = self.status()
            if snap.status != BrowserSessionStatus.RUNNING:
                if not auto_launch:
                    code = (
                        "BROWSER_SESSION_DISCONNECTED"
                        if snap.status == BrowserSessionStatus.DISCONNECTED
                        else "BROWSER_SESSION_NOT_ACTIVE"
                    )
                    return BrowserNavigationResult(
                        status=BrowserNavigationStatus.FAILED,
                        verification_level=BrowserVerificationLevel.FAILED,
                        mode=BrowserMode.MANAGED,
                        backend=snap.backend,
                        session_id=snap.session_id,
                        page_id=None,
                        requested_input=target,
                        resolved_url=norm_url,
                        final_url=None,
                        page_title=None,
                        http_status=None,
                        redirected=False,
                        error_code=code,
                        message="No active managed browser session; launch the browser first or enable auto_launch.",
                        duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    )
                launch_res = self.launch(
                    browser=browser,
                    headless=headless,
                    cancellation_token=cancellation_token,
                )
                if launch_res.status != BrowserNavigationStatus.SUCCESS:
                    return BrowserNavigationResult(
                        status=launch_res.status,
                        verification_level=BrowserVerificationLevel.FAILED,
                        mode=BrowserMode.MANAGED,
                        backend=launch_res.backend,
                        session_id=launch_res.session_id,
                        page_id=None,
                        requested_input=target,
                        resolved_url=norm_url,
                        final_url=None,
                        page_title=None,
                        http_status=None,
                        redirected=False,
                        warnings=launch_res.warnings,
                        error_code=launch_res.error_code,
                        message=launch_res.message,
                        duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    )
                snap = self._sessions.get_snapshot()

            backend = self._sessions.get_active_backend()
            if backend is None:
                return BrowserNavigationResult(
                    status=BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=snap.backend,
                    session_id=snap.session_id,
                    page_id=None,
                    requested_input=target,
                    resolved_url=norm_url,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code="BROWSER_SESSION_NOT_ACTIVE",
                    message="Managed browser backend became unavailable before navigation.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            default_timeout_s = float(getattr(cfg.browser, "navigation_timeout_seconds", 30))
            eff_timeout_s = (
                min(float(timeout_seconds), default_timeout_s)
                if timeout_seconds is not None
                else default_timeout_s
            )
            nav_timeout_ms = max(int(eff_timeout_s * 1000), 1000)
            allow_local = bool(getattr(cfg.browser, "allow_local_network_targets", False))
            try:
                nav_out = backend.navigate(
                    url=norm_url,
                    timeout_ms=nav_timeout_ms,
                    allow_local_network=allow_local,
                    allow_test_fixture_loopback=self._allow_test_fixture_loopback,
                    cancellation_token=cancellation_token,
                )
            except BrowserBlockedTargetError as exc:
                return BrowserNavigationResult(
                    status=BrowserNavigationStatus.BLOCKED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=snap.backend,
                    session_id=snap.session_id,
                    page_id=snap.active_page_id,
                    requested_input=target,
                    resolved_url=norm_url,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            except BrowserSessionError as exc:
                self._cleanup_disconnected_session()
                return BrowserNavigationResult(
                    status=BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=snap.backend,
                    session_id=snap.session_id,
                    page_id=None,
                    requested_input=target,
                    resolved_url=norm_url,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            except BrowserNavigationError as exc:
                local_net = self.reliability.network.get_local_status()
                bf = classify_failure(
                    request_id=f"nav_{snap.session_id or 'none'}",
                    tool_id="browser.navigate",
                    stage=OperationStage.MUTATION_SUBMITTED,
                    exception=exc,
                    error_code=exc.error_code,
                    cancelled=(exc.error_code == "BROWSER_CANCELLED"),
                    browser_connected=self._sessions.check_liveness(),
                    network_observation=local_net,
                    message_hint=str(exc),
                )
                rec = evaluate_recovery_policy(bf, is_read_only_operation=False, cancelled=(exc.error_code == "BROWSER_CANCELLED"))
                self.reliability.record_failure(bf, rec, session_id=snap.session_id, page_id=snap.active_page_id)
                st = (
                    BrowserNavigationStatus.CANCELLED
                    if exc.error_code == "BROWSER_CANCELLED"
                    else (
                        BrowserNavigationStatus.TIMEOUT
                        if exc.error_code == "BROWSER_NAVIGATION_TIMEOUT"
                        else BrowserNavigationStatus.FAILED
                    )
                )
                return BrowserNavigationResult(
                    status=st,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=snap.backend,
                    session_id=snap.session_id,
                    page_id=snap.active_page_id,
                    requested_input=target,
                    resolved_url=norm_url,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            except Exception as exc:  # noqa: BLE001
                return BrowserNavigationResult(
                    status=BrowserNavigationStatus.FAILED,
                    verification_level=BrowserVerificationLevel.FAILED,
                    mode=BrowserMode.MANAGED,
                    backend=snap.backend,
                    session_id=snap.session_id,
                    page_id=snap.active_page_id,
                    requested_input=target,
                    resolved_url=norm_url,
                    final_url=None,
                    page_title=None,
                    http_status=None,
                    redirected=False,
                    error_code="BROWSER_NAVIGATION_FAILED",
                    message=f"Unexpected navigation failure: {exc}",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            self._sessions.update_page_state(
                page_id=nav_out.page_id,
                url=nav_out.final_url,
                title=nav_out.page_title,
            )
            dur = round((time.perf_counter() - t0) * 1000.0, 2)
            http_status = nav_out.http_status
            if http_status is not None and http_status >= 400:
                bf_http = classify_failure(
                    request_id=f"nav_{snap.session_id or 'none'}",
                    tool_id="browser.navigate",
                    stage=OperationStage.NAVIGATION_OBSERVED,
                    http_status=http_status,
                    browser_connected=True,
                )
                self.reliability.record_failure(bf_http, session_id=snap.session_id, page_id=nav_out.page_id)
                self._logger.warning(
                    "browser_http_error session=%s url=%s status=%s",
                    snap.session_id,
                    nav_out.final_url,
                    http_status,
                )
                return BrowserNavigationResult(
                    status=BrowserNavigationStatus.HTTP_ERROR,
                    verification_level=BrowserVerificationLevel.VERIFIED,
                    mode=BrowserMode.MANAGED,
                    backend=snap.backend,
                    session_id=snap.session_id,
                    page_id=nav_out.page_id,
                    requested_input=target,
                    resolved_url=nav_out.resolved_url,
                    final_url=nav_out.final_url,
                    page_title=nav_out.page_title,
                    http_status=http_status,
                    redirected=nav_out.redirected,
                    warnings=nav_out.warnings,
                    error_code="BROWSER_HTTP_ERROR",
                    message=f"Page returned HTTP status {http_status} for '{nav_out.final_url}'.",
                    duration_ms=dur,
                )

            from urllib.parse import urlsplit as _us

            fin_host = (_us(nav_out.final_url or norm_url).hostname or "").lower() or None
            self.reliability.network.record_passive_outcome(fin_host, reachable=True, summary=f"HTTP {http_status or 200}")

            self._logger.info(
                "browser_navigated session=%s final_url=%s http_status=%s",
                snap.session_id,
                nav_out.final_url,
                http_status,
            )
            return BrowserNavigationResult(
                status=BrowserNavigationStatus.SUCCESS,
                verification_level=BrowserVerificationLevel.VERIFIED,
                mode=BrowserMode.MANAGED,
                backend=snap.backend,
                session_id=snap.session_id,
                page_id=nav_out.page_id,
                requested_input=target,
                resolved_url=nav_out.resolved_url,
                final_url=nav_out.final_url,
                page_title=nav_out.page_title,
                http_status=http_status,
                redirected=nav_out.redirected,
                warnings=nav_out.warnings,
                message=(
                    f"Navigated to '{nav_out.final_url}' "
                    f"(title='{nav_out.page_title or 'untitled'}', status={http_status if http_status is not None else 'n/a'})."
                ),
                duration_ms=dur,
            )

    def get_page_info(self) -> BrowserPageInfo:
        """Observe live page URL, title, and state for the active managed browser session."""
        with self._sessions.lock:
            snap = self.status()
            if snap.status != BrowserSessionStatus.RUNNING:
                code = (
                    "BROWSER_SESSION_DISCONNECTED"
                    if snap.status == BrowserSessionStatus.DISCONNECTED
                    else "BROWSER_SESSION_NOT_ACTIVE"
                )
                raise BrowserSessionError(
                    "No active managed browser session.",
                    error_code=code,
                )
            backend = self._sessions.get_active_backend()
            if backend is None:
                raise BrowserSessionError(
                    "No active managed browser backend.",
                    error_code="BROWSER_SESSION_NOT_ACTIVE",
                )
            info = backend.get_page_info()
            self._sessions.update_page_state(
                page_id=info.page_id,
                url=info.url,
                title=info.title,
            )
            return info

    def get_current_url(self) -> str | None:
        return self.get_page_info().url

    def close(self, *, dry_run: bool = False) -> BrowserCloseResult:
        """Gracefully close only the JARVIS-owned managed browser session and release profile."""
        t0 = time.perf_counter()
        with self._sessions.lock:
            snap = self.status()
            if snap.status not in {BrowserSessionStatus.RUNNING, BrowserSessionStatus.DISCONNECTED, BrowserSessionStatus.STARTING}:
                return BrowserCloseResult(
                    status=BrowserNavigationStatus.SUCCESS,
                    closed_session_id=None,
                    cleanup_state="NOT_NEEDED",
                    profile_removed=False,
                    message="No active JARVIS managed browser session to close.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            if dry_run:
                return BrowserCloseResult(
                    status=BrowserNavigationStatus.DRY_RUN,
                    closed_session_id=snap.session_id,
                    cleanup_state="NOT_NEEDED",
                    profile_removed=False,
                    message=f"Dry-run: would close managed browser session '{snap.session_id}'.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            backend, profile, sid = self._sessions.mark_closing()
            warnings: list[str] = []
            cleanup_ok = True
            if backend is not None:
                try:
                    b_ok, b_warn = backend.close()
                    warnings.extend(b_warn)
                    if not b_ok:
                        cleanup_ok = False
                except Exception as exc:  # noqa: BLE001
                    cleanup_ok = False
                    warnings.append(f"Error closing browser backend: {exc}")

            profile_removed = False
            if profile is not None:
                try:
                    cfg = self._get_config()
                    p_removed, p_warn = self._get_profile_manager(cfg).release_profile(profile)
                    profile_removed = p_removed
                    warnings.extend(p_warn)
                except Exception as exc:  # noqa: BLE001
                    cleanup_ok = False
                    warnings.append(f"Error releasing isolated profile: {exc}")

            self._sessions.finish_closed(cleanup_failed=not cleanup_ok)
            dur = round((time.perf_counter() - t0) * 1000.0, 2)
            self._logger.info(
                "browser_closed session=%s cleanup_ok=%s profile_removed=%s",
                sid,
                cleanup_ok,
                profile_removed,
            )
            return BrowserCloseResult(
                status=BrowserNavigationStatus.SUCCESS if cleanup_ok else BrowserNavigationStatus.FAILED,
                closed_session_id=sid,
                cleanup_state="COMPLETE" if cleanup_ok else "CLEANUP_FAILED",
                profile_removed=profile_removed,
                warnings=tuple(warnings),
                error_code=None if cleanup_ok else "BROWSER_CLEANUP_FAILED",
                message=(
                    f"Closed JARVIS managed browser session '{sid}' cleanly."
                    if cleanup_ok
                    else f"Managed browser session '{sid}' closed with cleanup warnings."
                ),
                duration_ms=dur,
            )

    # --- Managed Tab & History Delegators (Phase 03, Part 3.4) ---

    def list_tabs(self) -> TabActionResult:
        return self.tabs.list_tabs()

    def new_tab(
        self,
        *,
        target: str | None = None,
        select: bool = True,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> TabActionResult:
        return self.tabs.new_tab(
            target=target,
            select=select,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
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
        return self.tabs.select_tab(
            page_id=page_id,
            index=index,
            title=title,
            host=host,
            expected_generation=expected_generation,
            dry_run=dry_run,
        )

    def next_tab(self, *, dry_run: bool = False) -> TabActionResult:
        return self.tabs.next_tab(dry_run=dry_run)

    def previous_tab(self, *, dry_run: bool = False) -> TabActionResult:
        return self.tabs.previous_tab(dry_run=dry_run)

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
        return self.tabs.close_tab(
            page_id=page_id,
            index=index,
            title=title,
            host=host,
            confirmed=confirmed,
            dry_run=dry_run,
        )

    def back(
        self,
        *,
        page_id: str | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> HistoryNavigationResult:
        return self.history.back(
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
        return self.history.forward(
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
        return self.history.reload(
            page_id=page_id,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    # --- Browser Media Delegators (Phase 03, Part 3.4) ---

    def media_status(self, *, page_id: str | None = None, media_index: int | None = None) -> MediaActionResult:
        return self.browser_media.status(page_id=page_id, media_index=media_index)

    def media_play(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> MediaActionResult:
        return self.browser_media.play(
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def media_pause(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        return self.browser_media.pause(page_id=page_id, media_index=media_index, dry_run=dry_run)

    def media_resume(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> MediaActionResult:
        return self.browser_media.resume(
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def media_toggle(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> MediaActionResult:
        return self.browser_media.toggle(
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def media_enter_fullscreen(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        return self.browser_media.enter_fullscreen(
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
        )

    def media_exit_fullscreen(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        return self.browser_media.exit_fullscreen(
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
        )

    def media_set_volume(
        self,
        *,
        percent: int,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        return self.browser_media.set_volume(
            percent=percent,
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
        )

    def media_mute(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        return self.browser_media.mute(page_id=page_id, media_index=media_index, dry_run=dry_run)

    def media_unmute(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        return self.browser_media.unmute(page_id=page_id, media_index=media_index, dry_run=dry_run)

    def media_seek_relative(
        self,
        *,
        offset_seconds: float,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        return self.browser_media.seek_relative(
            offset_seconds=offset_seconds,
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
        )

    def media_seek_to(
        self,
        *,
        position_seconds: float,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        return self.browser_media.seek_to(
            position_seconds=position_seconds,
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
        )

    def media_set_speed(
        self,
        *,
        rate: float,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        return self.browser_media.set_speed(
            rate=rate,
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
        )

    # --- DOM Result Selection & Phase 03 Reliability Delegators (Parts 3.3 prereq & 3.5) ---

    def inspect_search_results(self, *, page_id: str | None = None, video_only: bool = True) -> DomExtractionResult:
        return self.dom.inspect_search_results(page_id=page_id, video_only=video_only)

    def open_video_result(
        self,
        *,
        index: int = 1,
        page_id: str | None = None,
        expected_generation: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> VideoResultActionResult:
        return self.dom.open_video_result(
            index=index,
            page_id=page_id,
            expected_generation=expected_generation,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def play_result(
        self,
        *,
        index: int = 1,
        page_id: str | None = None,
        expected_generation: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> VideoResultActionResult:
        return self.dom.play_result(
            index=index,
            page_id=page_id,
            expected_generation=expected_generation,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def network_status(self, *, destination_host: str | None = None) -> NetworkObservation:
        return self.reliability.network.get_local_status(destination_host=destination_host)

    def network_diagnose(
        self,
        *,
        provider: str | None = None,
        authorized: bool = False,
        allow_external_probes: bool | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> NetworkObservation:
        cfg = self._get_config()
        ncfg = getattr(cfg, "network", None)
        ext_allowed = (
            allow_external_probes
            if allow_external_probes is not None
            else (bool(getattr(ncfg, "allow_external_probes", False)) if ncfg else False)
        )
        return self.reliability.network.diagnose_destination(
            provider=provider,
            allow_external_probes=ext_allowed,
            authorized=authorized,
            cache_seconds=int(getattr(ncfg, "observation_cache_seconds", 30)) if ncfg else 30,
            timeout_seconds=float(getattr(ncfg, "probe_timeout_seconds", 5)) if ncfg else 5.0,
            max_deadline_seconds=float(getattr(ncfg, "max_probe_deadline_seconds", 10)) if ncfg else 10.0,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def failure_status(self) -> dict[str, Any]:
        return self.reliability.get_failure_status()

    def recovery_status(self) -> dict[str, Any]:
        return self.reliability.get_recovery_status(self)

    def recovery_reinspect(self, *, dry_run: bool = False) -> dict[str, Any]:
        return self.reliability.reinspect_current_page(self, dry_run=dry_run)

    def recovery_clear_context(self) -> dict[str, Any]:
        return self.reliability.clear_context()

    def recovery_restart_session(
        self,
        *,
        confirmed: bool = False,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> dict[str, Any]:
        return self.reliability.restart_managed_session(
            self,
            confirmed=confirmed,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )

    def close_owned_resources(self) -> None:
        """Close any active managed browser resources during application shutdown."""
        self.close()

    @staticmethod
    def is_playwright_ready() -> tuple[bool, str | None]:
        return is_playwright_available()
