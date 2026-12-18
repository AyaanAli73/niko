"""Search execution service integrating provider URL building, BrowserToolService, verification, and session state."""

from __future__ import annotations

import hashlib
import logging
import time
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.models import (
    BrowserNavigationStatus,
    BrowserSessionStatus,
)
from jarvis_lite.tools.browser_control.search.errors import (
    SearchContextError,
    SearchError,
    SearchProviderError,
    SearchQueryError,
    SearchUrlError,
)
from jarvis_lite.tools.browser_control.search.models import (
    SearchOutcome,
    SearchProvider,
    SearchRequest,
    SearchResult,
    SearchSessionState,
)
from jarvis_lite.tools.browser_control.search.providers import SearchProviderRegistry
from jarvis_lite.tools.browser_control.search.query_validation import validate_search_query
from jarvis_lite.tools.browser_control.search.search_state import SearchSessionStateManager
from jarvis_lite.tools.browser_control.search.search_verification import verify_search_navigation
from jarvis_lite.tools.browser_control.search.url_builder import build_search_url


def _is_cancelled(token: Any) -> bool:
    if token is None:
        return False
    if hasattr(token, "is_cancelled"):
        return bool(token.is_cancelled())
    if hasattr(token, "is_set"):
        return bool(token.is_set())
    return False


def _query_ref(query: str) -> str:
    digest = hashlib.sha256(query.encode("utf-8", errors="replace")).hexdigest()[:10]
    return f"q_{digest}"


def _sanitize_error_message(raw_msg: str, search_url: str | None = None, query: str | None = None) -> str:
    msg = str(raw_msg or "Search operation failed.")
    if search_url and search_url in msg:
        msg = msg.replace(search_url, "<redacted_search_url>")
    if query and len(query) >= 4 and query in msg:
        msg = msg.replace(query, "<redacted_query>")
    return msg


class SearchToolService:
    """High-level coordinator reusing Part 3.1 BrowserToolService for verified web searches."""

    def __init__(
        self,
        *,
        browser_service: BrowserToolService | None = None,
        config_manager: ConfigurationManager | None = None,
        provider_registry: SearchProviderRegistry | None = None,
        state_manager: SearchSessionStateManager | None = None,
        logger: logging.Logger | None = None,
        allow_test_fixture_loopback: bool = False,
    ) -> None:
        self._cfg_mgr = config_manager
        self._browser = browser_service
        self._registry = provider_registry
        self._state = state_manager
        self._logger = logger or logging.getLogger("jarvis_lite.browser.search")
        self._allow_test_fixture_loopback = allow_test_fixture_loopback

    def _get_config(self) -> Any:
        if self._cfg_mgr is not None:
            try:
                return self._cfg_mgr.get_config()
            except Exception:  # noqa: BLE001
                return self._cfg_mgr.load().config
        mgr = ConfigurationManager(project_root=resolve_project_root())
        self._cfg_mgr = mgr
        return mgr.load().config

    def _get_browser(self, cfg: Any) -> BrowserToolService:
        if self._browser is None:
            self._browser = BrowserToolService(
                project_root=getattr(self._cfg_mgr, "_project_root", None),
                config_manager=self._cfg_mgr,
                allow_test_fixture_loopback=self._allow_test_fixture_loopback,
            )
        return self._browser

    def _get_registry(self, cfg: Any) -> SearchProviderRegistry:
        if self._registry is not None:
            return self._registry
        sc = cfg.search
        overrides = {
            "google": bool(sc.google_enabled),
            "youtube": bool(sc.youtube_enabled),
        }
        self._registry = SearchProviderRegistry(
            default_provider_id=sc.default_provider,
            enabled_overrides=overrides,
        )
        return self._registry

    def _get_state(self, cfg: Any) -> SearchSessionStateManager:
        if self._state is None:
            self._state = SearchSessionStateManager(
                retain_session_context=bool(cfg.search.retain_session_context)
            )
        return self._state

    def list_providers(self) -> tuple[SearchProvider, ...]:
        cfg = self._get_config()
        return self._get_registry(cfg).list_providers()

    def get_default_provider(self) -> SearchProvider:
        cfg = self._get_config()
        return self._get_registry(cfg).get_default_provider()

    def get_session_state(self) -> SearchSessionState:
        cfg = self._get_config()
        return self._get_state(cfg).get_snapshot()

    def clear_session_state(self) -> dict[str, Any]:
        cfg = self._get_config()
        self._get_state(cfg).clear()
        self._logger.info("search_context_cleared")
        return {"cleared": True, "message": "In-memory search session context cleared."}

    def search_google(
        self,
        query: str,
        *,
        request_id: str = "",
        browser_mode: str | None = None,
        dry_run: bool = False,
        timeout_seconds: float | None = None,
        cancellation_token: Any = None,
    ) -> SearchResult:
        return self.execute_search(
            SearchRequest(
                request_id=request_id or "req_google",
                provider_id="google",
                query=query,
                browser_mode=browser_mode or self._get_config().search.default_browser_mode,
                dry_run=dry_run,
                timeout_seconds=timeout_seconds,
            ),
            cancellation_token=cancellation_token,
        )

    def search_youtube(
        self,
        query: str,
        *,
        request_id: str = "",
        browser_mode: str | None = None,
        dry_run: bool = False,
        timeout_seconds: float | None = None,
        cancellation_token: Any = None,
    ) -> SearchResult:
        return self.execute_search(
            SearchRequest(
                request_id=request_id or "req_youtube",
                provider_id="youtube",
                query=query,
                browser_mode=browser_mode or self._get_config().search.default_browser_mode,
                dry_run=dry_run,
                timeout_seconds=timeout_seconds,
            ),
            cancellation_token=cancellation_token,
        )

    def repeat_last_search(
        self,
        *,
        provider_id: str | None = None,
        request_id: str = "",
        browser_mode: str | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> SearchResult:
        cfg = self._get_config()
        st = self._get_state(cfg)
        target = st.get_repeatable_target(provider_id=provider_id)
        if target is None:
            raise SearchContextError(
                "No verified or accepted search exists in the current session to repeat.",
                error_code="SEARCH_CONTEXT_NOT_FOUND",
            )
        prev_prov, prev_query, prev_mode = target
        return self.execute_search(
            SearchRequest(
                request_id=request_id or "req_repeat",
                provider_id=prev_prov,
                query=prev_query,
                browser_mode=browser_mode or prev_mode,
                dry_run=dry_run,
            ),
            cancellation_token=cancellation_token,
        )

    def execute_search(
        self,
        request: SearchRequest,
        *,
        cancellation_token: Any = None,
    ) -> SearchResult:
        """Validate, encode, navigate, and verify a single web search request."""
        t0 = time.monotonic()
        cfg = self._get_config()
        sc = cfg.search
        mode = str(request.browser_mode or sc.default_browser_mode or "managed").strip().lower()

        def _dur() -> float:
            return round((time.monotonic() - t0) * 1000.0, 2)

        def _fail(
            outcome: SearchOutcome,
            error_code: str,
            msg: str,
            *,
            provider_id: str = request.provider_id or "unknown",
            q_ref: str = "q_invalid",
            q_len: int = 0,
            req_url: str | None = None,
            obs_url: str | None = None,
            obs_query: str | None = None,
            session_id: str | None = None,
            page_id: str | None = None,
            http_status: int | None = None,
            dest_ok: bool = False,
            q_ok: bool = False,
            warnings: tuple[str, ...] = (),
        ) -> SearchResult:
            self._logger.info(
                "provider=%s mode=%s query_length=%s outcome=%s error=%s duration_ms=%s",
                provider_id,
                mode,
                q_len,
                outcome.value,
                error_code,
                _dur(),
            )
            return SearchResult(
                request_id=request.request_id,
                provider_id=provider_id,
                query_reference=q_ref,
                requested_search_url=req_url,
                observed_url=obs_url,
                observed_query=obs_query,
                browser_mode=mode,
                browser_session_id=session_id,
                page_id=page_id,
                http_status=http_status,
                navigation_verified=dest_ok,
                query_verified=q_ok,
                result_content_verified=False,
                outcome=outcome,
                duration_ms=_dur(),
                warnings=warnings,
                error_code=error_code,
                message=msg,
                query_length=q_len,
            )

        # 0. Feature & config gates
        if not cfg.automation.enabled or not cfg.automation.browser_enabled or not cfg.browser.enabled or not sc.enabled:
            return _fail(
                SearchOutcome.PERMISSION_DENIED,
                "BROWSER_FEATURE_DISABLED",
                "Search automation is disabled in configuration.",
            )

        if mode not in {"managed", "default"}:
            return _fail(
                SearchOutcome.FAILED,
                "INVALID_ARGUMENT",
                f"Unsupported browser_mode '{mode}'; expected 'managed' or 'default'.",
            )
        if mode == "default" and not sc.allow_default_browser_mode:
            return _fail(
                SearchOutcome.PERMISSION_DENIED,
                "BROWSER_FEATURE_DISABLED",
                "Default browser mode for search is disabled in configuration.",
            )

        # 1. Pre-validation cancellation
        if _is_cancelled(cancellation_token):
            return _fail(
                SearchOutcome.CANCELLED,
                "CANCELLED",
                "Search cancelled before query validation.",
            )

        # 2. Provider resolution & availability
        reg = self._get_registry(cfg)
        try:
            prov_key = request.provider_id or sc.default_provider
            provider = reg.resolve_provider_alias(prov_key)
        except SearchProviderError as exc:
            return _fail(
                SearchOutcome.SEARCH_PROVIDER_UNAVAILABLE,
                exc.error_code,
                str(exc),
            )

        if not provider.enabled:
            return _fail(
                SearchOutcome.SEARCH_PROVIDER_UNAVAILABLE,
                "SEARCH_PROVIDER_DISABLED",
                f"Search provider '{provider.display_name}' is currently disabled in configuration.",
                provider_id=provider.provider_id,
            )

        # 3. Literal query validation
        try:
            v_query = validate_search_query(
                request.query,
                max_length=int(sc.max_query_length),
                max_utf8_bytes=int(sc.max_query_bytes),
            )
        except SearchQueryError as exc:
            out_enum = (
                SearchOutcome.SEARCH_QUERY_MISSING
                if exc.error_code == "SEARCH_QUERY_MISSING"
                else SearchOutcome.SEARCH_QUERY_INVALID
            )
            return _fail(
                out_enum,
                exc.error_code,
                str(exc),
                provider_id=provider.provider_id,
            )

        q_ref = _query_ref(v_query.raw_query)

        # 4. Safe single-pass URL construction & validation
        try:
            search_url = build_search_url(
                provider,
                v_query.raw_query,
                allow_test_fixture_loopback=self._allow_test_fixture_loopback,
            )
        except SearchUrlError as exc:
            return _fail(
                SearchOutcome.SEARCH_QUERY_INVALID,
                exc.error_code,
                str(exc),
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
            )

        # 5. Policy gate: Internet connectivity setting for external search destinations
        is_local_test_host = provider.canonical_host.startswith("127.0.0.1")
        if not is_local_test_host and not cfg.browser.allow_internet:
            return _fail(
                SearchOutcome.PERMISSION_DENIED,
                "BROWSER_INTERNET_DISABLED",
                "Online web searches require '[browser].allow_internet = true'.",
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
            )

        # 6. Pre-browser cancellation check
        if _is_cancelled(cancellation_token):
            return _fail(
                SearchOutcome.CANCELLED,
                "CANCELLED",
                "Search cancelled before browser initialization.",
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
            )

        browser_svc = self._get_browser(cfg)
        state_mgr = self._get_state(cfg)

        # 7. Dry-run inspection without launching browser or recording history
        if request.dry_run:
            if mode == "managed":
                snap = browser_svc.status()
                if snap.status != BrowserSessionStatus.RUNNING:
                    pw_ok, pw_reason = browser_svc.is_playwright_ready()
                    if not pw_ok:
                        return _fail(
                            SearchOutcome.BROWSER_UNAVAILABLE,
                            "BROWSER_PLAYWRIGHT_MISSING",
                            pw_reason or "Managed browser Playwright runtime unavailable.",
                            provider_id=provider.provider_id,
                            q_ref=q_ref,
                            q_len=v_query.char_length,
                            req_url=search_url,
                        )
            self._logger.info(
                "provider=%s mode=%s query_length=%s outcome=DRY_RUN_COMPLETED duration_ms=%s",
                provider.provider_id,
                mode,
                v_query.char_length,
                _dur(),
            )
            return SearchResult(
                request_id=request.request_id,
                provider_id=provider.provider_id,
                query_reference=q_ref,
                requested_search_url=search_url,
                observed_url=None,
                observed_query=None,
                browser_mode=mode,
                browser_session_id=None,
                page_id=None,
                http_status=None,
                navigation_verified=False,
                query_verified=False,
                result_content_verified=False,
                outcome=SearchOutcome.DRY_RUN_COMPLETED,
                duration_ms=_dur(),
                warnings=("Dry-run completed; no browser launched and no network search was sent.",),
                error_code=None,
                message=(
                    f"Dry-run: would search {provider.display_name} in {mode} browser mode "
                    f"(query_length={v_query.char_length})."
                ),
                query_length=v_query.char_length,
                query_matched_text=v_query.raw_query,
            )

        # Record requested attempt cleanly (never treated as verified history)
        state_mgr.record_requested(
            provider_id=provider.provider_id,
            query=v_query.raw_query,
            browser_mode=mode,
            outcome="REQUESTED",
        )

        # 8. Unmanaged OS default browser dispatch (explicitly unverified)
        if mode == "default":
            nav_res = browser_svc.open_external_url(
                search_url,
                dry_run=False,
                cancellation_token=cancellation_token,
            )
            if nav_res.status == BrowserNavigationStatus.CANCELLED:
                return _fail(
                    SearchOutcome.CANCELLED,
                    "CANCELLED",
                    "External search cancelled before dispatch.",
                    provider_id=provider.provider_id,
                    q_ref=q_ref,
                    q_len=v_query.char_length,
                    req_url=search_url,
                )
            if nav_res.status != BrowserNavigationStatus.NAVIGATION_REQUESTED:
                return _fail(
                    SearchOutcome.BROWSER_UNAVAILABLE,
                    nav_res.error_code or "BROWSER_LAUNCH_FAILED",
                    _sanitize_error_message(nav_res.message, search_url, v_query.raw_query),
                    provider_id=provider.provider_id,
                    q_ref=q_ref,
                    q_len=v_query.char_length,
                    req_url=search_url,
                )

            state_mgr.record_accepted_external(
                provider_id=provider.provider_id,
                query=v_query.raw_query,
                browser_mode="default",
                url=search_url,
                outcome=SearchOutcome.SEARCH_NAVIGATION_REQUESTED.value,
            )
            self._logger.info(
                "provider=%s mode=default query_length=%s outcome=SEARCH_NAVIGATION_REQUESTED duration_ms=%s",
                provider.provider_id,
                v_query.char_length,
                _dur(),
            )
            return SearchResult(
                request_id=request.request_id,
                provider_id=provider.provider_id,
                query_reference=q_ref,
                requested_search_url=search_url,
                observed_url=None,
                observed_query=None,
                browser_mode="default",
                browser_session_id=None,
                page_id=None,
                http_status=None,
                navigation_verified=False,
                query_verified=False,
                result_content_verified=False,
                outcome=SearchOutcome.SEARCH_NAVIGATION_REQUESTED,
                duration_ms=_dur(),
                warnings=nav_res.warnings,
                error_code=None,
                message=f"Sir, {provider.display_name} par search request default browser ko bhej di hai (page load unverified).",
                query_length=v_query.char_length,
            )

        # 9. Managed mode execution with combined monotonic deadline
        op_deadline = float(
            min(
                request.timeout_seconds if request.timeout_seconds is not None else sc.max_operation_timeout_seconds,
                sc.max_operation_timeout_seconds,
            )
        )
        deadline_at = t0 + max(op_deadline, 2.0)

        snap = browser_svc.status()
        if snap.status != BrowserSessionStatus.RUNNING:
            if _is_cancelled(cancellation_token):
                return _fail(
                    SearchOutcome.CANCELLED,
                    "CANCELLED",
                    "Search cancelled before launching managed browser.",
                    provider_id=provider.provider_id,
                    q_ref=q_ref,
                    q_len=v_query.char_length,
                    req_url=search_url,
                )
            launch_res = browser_svc.launch(cancellation_token=cancellation_token)
            if launch_res.status == BrowserNavigationStatus.CANCELLED:
                return _fail(
                    SearchOutcome.CANCELLED,
                    "CANCELLED",
                    "Search cancelled during browser launch.",
                    provider_id=provider.provider_id,
                    q_ref=q_ref,
                    q_len=v_query.char_length,
                    req_url=search_url,
                )
            if launch_res.status != BrowserNavigationStatus.SUCCESS:
                return _fail(
                    SearchOutcome.BROWSER_UNAVAILABLE,
                    launch_res.error_code or "BROWSER_LAUNCH_FAILED",
                    _sanitize_error_message(launch_res.message),
                    provider_id=provider.provider_id,
                    q_ref=q_ref,
                    q_len=v_query.char_length,
                    req_url=search_url,
                )

        remaining_budget = deadline_at - time.monotonic()
        if remaining_budget <= 0.5:
            return _fail(
                SearchOutcome.SEARCH_TIMEOUT,
                "SEARCH_TIMEOUT",
                "Combined launch and search deadline expired before navigation could begin.",
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
            )

        if _is_cancelled(cancellation_token):
            return _fail(
                SearchOutcome.CANCELLED,
                "CANCELLED",
                "Search cancelled before navigation; no network search request sent.",
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
            )

        nav_timeout = min(float(sc.navigation_timeout_seconds), remaining_budget)
        nav_res = browser_svc.navigate(
            search_url,
            auto_launch=False,
            cancellation_token=cancellation_token,
            timeout_seconds=nav_timeout,
        )

        # Handle navigation-stage outcomes before verification
        if nav_res.status == BrowserNavigationStatus.CANCELLED:
            return _fail(
                SearchOutcome.CANCELLED,
                "CANCELLED",
                "Search navigation cancelled.",
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
                session_id=nav_res.session_id,
                page_id=nav_res.page_id,
            )
        if nav_res.status == BrowserNavigationStatus.TIMEOUT:
            return _fail(
                SearchOutcome.SEARCH_TIMEOUT,
                "SEARCH_TIMEOUT",
                f"{provider.display_name} search navigation timed out.",
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
                session_id=nav_res.session_id,
                page_id=nav_res.page_id,
            )
        if nav_res.status == BrowserNavigationStatus.BLOCKED:
            return _fail(
                SearchOutcome.PERMISSION_DENIED,
                nav_res.error_code or "BROWSER_REDIRECT_BLOCKED",
                _sanitize_error_message(nav_res.message, search_url, v_query.raw_query),
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
                session_id=nav_res.session_id,
                page_id=nav_res.page_id,
            )
        if nav_res.status == BrowserNavigationStatus.FAILED:
            err_code = nav_res.error_code or "SEARCH_NAVIGATION_FAILED"
            low_msg = (nav_res.message or "").lower()
            if err_code == "BROWSER_SESSION_DISCONNECTED":
                out_e = SearchOutcome.SESSION_DISCONNECTED
            elif err_code == "BROWSER_PAGE_CLOSED":
                out_e = SearchOutcome.PAGE_CLOSED
            elif "err_cert" in low_msg or "ssl" in low_msg or "tls" in low_msg or "certificate" in low_msg:
                out_e = SearchOutcome.TLS_ERROR
            else:
                out_e = SearchOutcome.NETWORK_ERROR
            return _fail(
                out_e,
                err_code,
                f"Sir, {provider.display_name} website se connection establish nahi ho paya ({_sanitize_error_message(nav_res.message, search_url, v_query.raw_query)}).",
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
                session_id=nav_res.session_id,
                page_id=nav_res.page_id,
            )

        if _is_cancelled(cancellation_token):
            return _fail(
                SearchOutcome.CANCELLED,
                "CANCELLED",
                "Search navigation was cancelled during verification.",
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
                obs_url=nav_res.final_url,
                session_id=nav_res.session_id,
                page_id=nav_res.page_id,
                http_status=nav_res.http_status,
            )

        # 10. Destination and decoded-query verification
        verif = verify_search_navigation(
            provider,
            v_query.raw_query,
            nav_res.final_url,
            http_status=nav_res.http_status,
        )

        if verif.outcome != SearchOutcome.SEARCH_NAVIGATION_VERIFIED:
            return _fail(
                verif.outcome,
                verif.error_code or "SEARCH_VERIFICATION_UNAVAILABLE",
                verif.message,
                provider_id=provider.provider_id,
                q_ref=q_ref,
                q_len=v_query.char_length,
                req_url=search_url,
                obs_url=nav_res.final_url,
                obs_query=verif.observed_query,
                session_id=nav_res.session_id,
                page_id=nav_res.page_id,
                http_status=nav_res.http_status,
                dest_ok=verif.destination_match,
                q_ok=verif.query_match,
            )

        # 11. Verified search: record in session-local state & log safely without raw query
        state_mgr.record_verified(
            provider_id=provider.provider_id,
            query=v_query.raw_query,
            url=nav_res.final_url or search_url,
            browser_mode="managed",
            session_id=nav_res.session_id,
            page_id=nav_res.page_id,
            outcome=SearchOutcome.SEARCH_NAVIGATION_VERIFIED.value,
        )
        dur = _dur()
        self._logger.info(
            "provider=%s mode=managed query_length=%s outcome=SEARCH_NAVIGATION_VERIFIED http_status=%s duration_ms=%s",
            provider.provider_id,
            v_query.char_length,
            nav_res.http_status,
            dur,
        )
        return SearchResult(
            request_id=request.request_id,
            provider_id=provider.provider_id,
            query_reference=q_ref,
            requested_search_url=search_url,
            observed_url=nav_res.final_url,
            observed_query=verif.observed_query,
            browser_mode="managed",
            browser_session_id=nav_res.session_id,
            page_id=nav_res.page_id,
            http_status=nav_res.http_status,
            navigation_verified=True,
            query_verified=True,
            result_content_verified=False,
            outcome=SearchOutcome.SEARCH_NAVIGATION_VERIFIED,
            duration_ms=dur,
            warnings=nav_res.warnings,
            error_code=None,
            message=(
                f"Sir, {provider.display_name} par '{v_query.raw_query}' ki search navigation verify ho gayi hai."
            ),
            query_length=v_query.char_length,
            query_matched_text=v_query.raw_query,
        )


__all__ = ["SearchError", "SearchToolService"]
