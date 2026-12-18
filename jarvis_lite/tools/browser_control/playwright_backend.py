"""Single-threaded Playwright backend driving installed Chrome or Edge channels safely."""

from __future__ import annotations

import queue
import threading
import time
from concurrent.futures import Future
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit

import psutil

from jarvis_lite.tools.browser_control.backend import (
    BackendHistoryOutput,
    BackendLaunchOutput,
    BackendMediaActionOutput,
    BackendMediaInspectionOutput,
    BackendNavigationOutput,
    BackendTabOperationOutput,
    BackendTabRecord,
)
from jarvis_lite.tools.browser_control.dom._dom_result_scripts import (
    _EXTRACT_DOM_RESULTS_SCRIPT,
    _INSPECT_PAGE_LANDMARKS_SCRIPT,
)
from jarvis_lite.tools.browser_control.errors import (
    BrowserBlockedTargetError,
    BrowserLaunchError,
    BrowserNavigationError,
    BrowserSessionError,
)
from jarvis_lite.tools.browser_control.media._dom_scripts import (
    _EXECUTE_MEDIA_ACTION_SCRIPT,
    _INSPECT_MEDIA_SCRIPT,
)
from jarvis_lite.tools.browser_control.models import (
    BrowserBackendInfo,
    BrowserBackendType,
    BrowserPageInfo,
    BrowserProfileSpec,
)
from jarvis_lite.tools.browser_control.reliability.exception_mapper import (
    map_native_browser_exception,
)
from jarvis_lite.tools.browser_control.tabs.errors import (
    HistoryNavigationError,
    TabClosedError,
    TabError,
    TabLimitError,
    TabNotFoundError,
)
from jarvis_lite.tools.browser_control.url_validator import validate_redirect_url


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


def _find_browser_pid_by_profile(profile_dir: str, exe_path: str | None) -> int | None:
    target_norm = profile_dir.replace("/", "\\").lower()
    exe_name = (exe_path.replace("/", "\\").split("\\")[-1].lower()) if exe_path else None
    try:
        for proc in psutil.process_iter(attrs=["pid", "name", "cmdline"]):
            name = (proc.info.get("name") or "").lower()
            if exe_name and name != exe_name:
                continue
            cmdline = " ".join(proc.info.get("cmdline") or []).replace("/", "\\").lower()
            if target_norm in cmdline and "--type=" not in cmdline:
                return int(proc.info["pid"])
    except (psutil.Error, OSError):
        return None
    return None


class PlaywrightBrowserBackend:
    """Dedicated single-worker-thread wrapper around Playwright's sync API."""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._queue: queue.Queue[tuple[Callable[[], Any], Future[Any]] | None] = queue.Queue()
        self._playwright: Any = None
        self._context: Any = None
        self._page: Any = None
        self._page_id: str = "P1"
        self._pages: dict[str, Any] = {}
        self._page_order: list[str] = []
        self._page_meta: dict[str, dict[str, Any]] = {}
        self._nav_generations: dict[str, int] = {}
        self._next_page_seq: int = 1
        self._creating_managed_tab: bool = False
        self._popup_warnings: list[str] = []
        self._max_managed_tabs: int = 4
        self._popup_policy: str = "validate_and_register"
        self._allow_local_network: bool = False
        self._allow_test_fixture_loopback: bool = False
        self._last_http_status: int | None = None
        self._last_redirected: bool = False
        self._session_id: str | None = None
        self._profile_dir: str | None = None
        self._exe_path: str | None = None
        self._closed: bool = True

    def configure_tab_policy(
        self,
        *,
        max_managed_tabs: int = 4,
        popup_policy: str = "validate_and_register",
        allow_local_network: bool = False,
        allow_test_fixture_loopback: bool = False,
    ) -> None:
        self._max_managed_tabs = max_managed_tabs
        self._popup_policy = popup_policy
        self._allow_local_network = allow_local_network
        self._allow_test_fixture_loopback = allow_test_fixture_loopback

    def _register_page_worker(
        self,
        page: Any,
        *,
        forced_id: str | None = None,
        opener_page_id: str | None = None,
        is_popup: bool = False,
    ) -> str:
        existing_id = self._find_page_id_for_obj_worker(page)
        if existing_id is not None:
            return existing_id
        if forced_id is not None:
            pid = forced_id
            try:
                seq = int(pid[1:])
                self._next_page_seq = max(self._next_page_seq, seq + 1)
            except ValueError:
                self._next_page_seq += 1
        else:
            pid = f"P{self._next_page_seq}"
            self._next_page_seq += 1

        self._pages[pid] = page
        if pid not in self._page_order:
            self._page_order.append(pid)
        self._nav_generations.setdefault(pid, 1)
        self._page_meta[pid] = {
            "opener_page_id": opener_page_id,
            "is_popup": is_popup,
            "http_status": None,
            "redirected": False,
            "last_url": str(getattr(page, "url", "") or ""),
        }

        def _on_frame_navigated(frame: Any) -> None:
            try:
                if frame == page.main_frame:
                    cur = str(page.url or "")
                    prev = self._page_meta.get(pid, {}).get("last_url", "")
                    if cur != prev:
                        self._nav_generations[pid] = self._nav_generations.get(pid, 1) + 1
                        self._page_meta[pid]["last_url"] = cur
            except Exception:  # noqa: BLE001
                pass

        def _on_close(_closed_page: Any = None) -> None:
            meta = self._page_meta.get(pid)
            if meta is not None:
                meta["closed"] = True
            if self._page_id == pid:
                # Reassign active page to most recent surviving managed tab if any remain
                for candidate_id in reversed(self._page_order):
                    if candidate_id == pid:
                        continue
                    cand = self._pages.get(candidate_id)
                    if cand is not None:
                        try:
                            if not cand.is_closed():
                                self._page_id = candidate_id
                                self._page = cand
                                return
                        except Exception:  # noqa: BLE001
                            pass

        try:
            page.on("framenavigated", _on_frame_navigated)
            page.on("close", _on_close)
        except Exception:  # noqa: BLE001
            pass
        return pid

    def _find_page_id_for_obj_worker(self, page_obj: Any) -> str | None:
        for pid, p in self._pages.items():
            if p == page_obj:
                return pid
        return None

    def _handle_popup_worker(self, popup_page: Any) -> None:
        try:
            if self._creating_managed_tab or self._find_page_id_for_obj_worker(popup_page) is not None:
                return
            if self._popup_policy == "deny_unmanaged":
                popup_page.close()
                self._popup_warnings.append("Blocked unexpected popup tab (popup_policy=deny_unmanaged).")
                return
            open_count = sum(1 for p in self._pages.values() if p is not None and not p.is_closed())
            if open_count >= self._max_managed_tabs:
                popup_page.close()
                self._popup_warnings.append(
                    f"Blocked popup tab: managed tab cap ({self._max_managed_tabs}) reached."
                )
                return
            opener_id = None
            try:
                opener = popup_page.opener()
                if opener is not None:
                    opener_id = self._find_page_id_for_obj_worker(opener)
            except Exception:  # noqa: BLE001
                opener_id = self._page_id
            popup_url = str(getattr(popup_page, "url", "") or "")
            if popup_url and popup_url != "about:blank":
                v = validate_redirect_url(
                    popup_url,
                    allow_local_network=self._allow_local_network,
                    allow_test_fixture_loopback=self._allow_test_fixture_loopback,
                )
                if not v.valid:
                    popup_page.close()
                    self._popup_warnings.append(f"Blocked popup tab target: {v.message}")
                    return
            new_pid = self._register_page_worker(
                popup_page,
                opener_page_id=opener_id or self._page_id,
                is_popup=True,
            )
            self._page_id = new_pid
            self._page = popup_page
        except Exception as exc:  # noqa: BLE001
            self._popup_warnings.append(f"Popup guard handled warning: {exc}")

    def _build_tab_records_worker(self) -> tuple[BackendTabRecord, ...]:
        records: list[BackendTabRecord] = []
        open_idx = 0
        for pid in list(self._page_order):
            page = self._pages.get(pid)
            if page is None:
                continue
            try:
                closed = bool(page.is_closed())
            except Exception:  # noqa: BLE001
                closed = True
            meta = self._page_meta.get(pid, {})
            if closed:
                meta["closed"] = True
                continue
            open_idx += 1
            try:
                cur_url = str(page.url or "")
                cur_title = str(page.title() or "")
            except Exception:  # noqa: BLE001
                cur_url = str(meta.get("last_url") or "")
                cur_title = ""
            records.append(
                BackendTabRecord(
                    page_id=pid,
                    index=open_idx,
                    url=cur_url,
                    title=cur_title,
                    is_active=(pid == self._page_id),
                    is_closed=False,
                    navigation_generation=self._nav_generations.get(pid, 1),
                    opener_page_id=meta.get("opener_page_id"),
                    is_popup=bool(meta.get("is_popup", False)),
                )
            )
        return tuple(records)

    def _navigate_page_with_guards_worker(
        self,
        page: Any,
        *,
        page_id: str,
        url: str | None,
        action: str,
        timeout_ms: int,
        allow_local_network: bool,
        allow_test_fixture_loopback: bool,
        cancellation_token: Any = None,
    ) -> tuple[int | None, str, str, bool]:
        if _is_cancelled(cancellation_token):
            raise BrowserNavigationError(
                "Browser navigation cancelled before start.",
                error_code="BROWSER_CANCELLED",
            )
        blocked_reason: list[str] = []

        def _route_guard(route: Any) -> None:
            req = route.request
            if req.is_navigation_request() and req.frame == page.main_frame:
                v = validate_redirect_url(
                    req.url,
                    allow_local_network=allow_local_network,
                    allow_test_fixture_loopback=allow_test_fixture_loopback,
                )
                if not v.valid:
                    blocked_reason.append(v.message)
                    route.abort("blockedbyclient")
                    return
            route.continue_()

        def _request_guard(req: Any) -> None:
            try:
                if req.is_navigation_request() and req.frame == page.main_frame:
                    v = validate_redirect_url(
                        req.url,
                        allow_local_network=allow_local_network,
                        allow_test_fixture_loopback=allow_test_fixture_loopback,
                    )
                    if not v.valid:
                        blocked_reason.append(v.message)
            except Exception:  # noqa: BLE001
                pass

        def _response_guard(resp: Any) -> None:
            try:
                if resp.frame == page.main_frame and resp.status in {301, 302, 303, 307, 308}:
                    loc = resp.headers.get("location")
                    if loc:
                        next_url = urljoin(resp.url, loc)
                        v = validate_redirect_url(
                            next_url,
                            allow_local_network=allow_local_network,
                            allow_test_fixture_loopback=allow_test_fixture_loopback,
                        )
                        if not v.valid:
                            blocked_reason.append(v.message)
            except Exception:  # noqa: BLE001
                pass

        page.on("request", _request_guard)
        page.on("response", _response_guard)
        page.route("**/*", _route_guard)
        response = None
        try:
            if action == "goto":
                response = page.goto(str(url), wait_until="domcontentloaded", timeout=timeout_ms)
            elif action == "back":
                response = page.go_back(wait_until="domcontentloaded", timeout=timeout_ms)
            elif action == "forward":
                response = page.go_forward(wait_until="domcontentloaded", timeout=timeout_ms)
            elif action == "reload":
                response = page.reload(wait_until="domcontentloaded", timeout=timeout_ms)
            else:
                raise ValueError(f"Unsupported page action: {action}")
        except Exception as exc:
            msg = str(exc)
            low = msg.lower()
            if blocked_reason:
                err_code = "HISTORY_REDIRECT_BLOCKED" if action in {"back", "forward", "reload"} else "BROWSER_REDIRECT_BLOCKED"
                raise BrowserBlockedTargetError(blocked_reason[0], error_code=err_code) from exc
            if _is_cancelled(cancellation_token):
                raise BrowserNavigationError(
                    "Browser navigation cancelled during page load.",
                    error_code="BROWSER_CANCELLED",
                ) from exc
            if "timeout" in low:
                raise BrowserNavigationError(
                    f"Navigation timed out after {timeout_ms} ms.",
                    error_code="BROWSER_NAVIGATION_TIMEOUT",
                ) from exc
            if "target closed" in low or "browser has been closed" in low:
                self._closed = True
                raise BrowserSessionError(
                    "Managed browser window was closed externally during navigation.",
                    error_code="BROWSER_SESSION_DISCONNECTED",
                ) from exc
            mapped = map_native_browser_exception(exc)
            mapped_code = (
                mapped.error_code
                if mapped.error_code
                in {
                    "DNS_ERROR",
                    "TLS_ERROR",
                    "CONNECTION_REFUSED",
                    "CONNECTION_RESET",
                    "PROXY_CONNECTION_FAILED",
                    "CONNECTION_TIMEOUT",
                    "INTERNET_UNAVAILABLE_LIKELY",
                    "DESTINATION_UNREACHABLE",
                }
                else "BROWSER_NAVIGATION_FAILED"
            )
            raise BrowserNavigationError(
                f"{mapped.summary} ({msg[:160]})",
                error_code=mapped_code,
            ) from exc
        finally:
            for ev_name, cb in (("request", _request_guard), ("response", _response_guard)):
                try:
                    page.remove_listener(ev_name, cb)
                except Exception:  # noqa: BLE001
                    pass
            try:
                page.unroute("**/*", _route_guard)
            except Exception:  # noqa: BLE001
                pass

        if blocked_reason:
            try:
                page.goto("about:blank", wait_until="domcontentloaded", timeout=3000)
            except Exception:  # noqa: BLE001
                pass
            err_code = "HISTORY_REDIRECT_BLOCKED" if action in {"back", "forward", "reload"} else "BROWSER_REDIRECT_BLOCKED"
            raise BrowserBlockedTargetError(blocked_reason[0], error_code=err_code)

        if _is_cancelled(cancellation_token):
            raise BrowserNavigationError(
                "Browser navigation cancelled after load.",
                error_code="BROWSER_CANCELLED",
            )

        final_url = str(page.url or "")
        if final_url and final_url != "about:blank":
            final_check = validate_redirect_url(
                final_url,
                allow_local_network=allow_local_network,
                allow_test_fixture_loopback=allow_test_fixture_loopback,
            )
            if not final_check.valid:
                try:
                    page.goto("about:blank", wait_until="domcontentloaded", timeout=3000)
                except Exception:  # noqa: BLE001
                    pass
                err_code = "HISTORY_REDIRECT_BLOCKED" if action in {"back", "forward", "reload"} else "BROWSER_REDIRECT_BLOCKED"
                raise BrowserBlockedTargetError(final_check.message, error_code=err_code)

        http_status = int(response.status) if response is not None else None
        try:
            title = str(page.title() or "")
        except Exception:  # noqa: BLE001
            title = ""
        navigated = response is not None if action in {"back", "forward"} else True
        if navigated:
            self._nav_generations[page_id] = self._nav_generations.get(page_id, 1) + 1
            if page_id in self._page_meta:
                self._page_meta[page_id]["last_url"] = final_url
                self._page_meta[page_id]["http_status"] = http_status
        return http_status, final_url, title, navigated

    def _ensure_worker_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._queue = queue.Queue()
        self._thread = threading.Thread(
            target=self._worker_loop,
            name="jarvis-playwright-worker",
            daemon=True,
        )
        self._thread.start()

    def _worker_loop(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                break
            fn, fut = item
            try:
                res = fn()
                if not fut.done():
                    fut.set_result(res)
            except BaseException as exc:  # noqa: BLE001
                if not fut.done():
                    fut.set_exception(exc)

    def _run_on_worker(self, fn: Callable[[], Any], *, timeout_seconds: float) -> Any:
        self._ensure_worker_thread()
        fut: Future[Any] = Future()
        self._queue.put((fn, fut))
        return fut.result(timeout=max(timeout_seconds, 1.0))

    def launch(
        self,
        *,
        session_id: str,
        backend_info: BrowserBackendInfo,
        profile_spec: BrowserProfileSpec,
        headless: bool,
        launch_timeout_ms: int,
    ) -> BackendLaunchOutput:
        def _do_launch() -> BackendLaunchOutput:
            from playwright.sync_api import sync_playwright

            self._playwright = sync_playwright().start()
            warnings: list[str] = []
            try:
                launch_kwargs: dict[str, Any] = {
                    "user_data_dir": profile_spec.profile_dir,
                    "channel": backend_info.channel,
                    "headless": headless,
                    "timeout": launch_timeout_ms,
                    "accept_downloads": False,
                    "ignore_https_errors": False,
                    "args": ["--no-first-run", "--no-default-browser-check"],
                }
                context = self._playwright.chromium.launch_persistent_context(**launch_kwargs)
            except Exception as exc:
                self._cleanup_worker_objects()
                msg = str(exc)
                low = msg.lower()
                if "timeout" in low:
                    raise BrowserLaunchError(
                        f"Timed out launching {backend_info.display_name}: {msg}",
                        error_code="BROWSER_LAUNCH_TIMEOUT",
                    ) from exc
                raise BrowserLaunchError(
                    f"Failed to launch {backend_info.display_name} via Playwright: {msg}",
                    error_code="BROWSER_LAUNCH_FAILED",
                ) from exc

            self._context = context
            self._session_id = session_id
            self._profile_dir = profile_spec.profile_dir
            self._exe_path = backend_info.executable_path
            self._closed = False

            self._pages.clear()
            self._page_order.clear()
            self._page_meta.clear()
            self._nav_generations.clear()
            self._popup_warnings.clear()
            self._next_page_seq = 1

            pages = list(context.pages)
            page = pages[0] if pages else context.new_page()
            # Keep single managed page initially to avoid extraneous popups/tabs
            for extra in pages[1:]:
                try:
                    extra.close()
                except Exception:  # noqa: BLE001
                    pass
            pid_first = self._register_page_worker(page, forced_id="P1")
            self._page = page
            self._page_id = pid_first
            self._last_http_status = None
            self._last_redirected = False

            try:
                context.on("page", self._handle_popup_worker)
            except Exception:  # noqa: BLE001
                pass

            pid = _find_browser_pid_by_profile(profile_spec.profile_dir, backend_info.executable_path)
            btype = (
                BrowserBackendType.EDGE_PLAYWRIGHT
                if backend_info.browser_id == "microsoft_edge"
                else BrowserBackendType.CHROME_PLAYWRIGHT
            )
            cur_url = page.url if page else "about:blank"
            try:
                cur_title = page.title() if page else ""
            except Exception:  # noqa: BLE001
                cur_title = ""
                warnings.append("Initial blank page title unavailable.")

            return BackendLaunchOutput(
                session_id=session_id,
                backend_type=btype,
                channel=backend_info.channel,
                executable_path=backend_info.executable_path,
                browser_pid=pid,
                page_id=self._page_id,
                current_url=cur_url,
                current_title=cur_title,
                warnings=tuple(warnings),
            )

        timeout_s = (launch_timeout_ms / 1000.0) + 5.0
        try:
            return self._run_on_worker(_do_launch, timeout_seconds=timeout_s)
        except TimeoutError as exc:
            self.close()
            raise BrowserLaunchError(
                "Timed out waiting for Playwright browser launch worker.",
                error_code="BROWSER_LAUNCH_TIMEOUT",
            ) from exc

    def _require_active_page_worker(self, page_id: str | None = None) -> tuple[str, Any]:
        if self._closed or self._context is None:
            raise BrowserSessionError(
                "No active managed browser session.",
                error_code="BROWSER_SESSION_NOT_ACTIVE",
            )
        pid = page_id or self._page_id
        page = self._pages.get(pid) if pid in self._pages else (self._page if pid == self._page_id else None)
        if page is None:
            raise TabNotFoundError(f"Managed tab '{pid}' was not found.", error_code="TAB_NOT_FOUND")
        if page.is_closed():
            raise TabClosedError(f"Managed tab '{pid}' has already been closed.", error_code="TAB_CLOSED")
        return pid, page

    def navigate(
        self,
        *,
        url: str,
        timeout_ms: int,
        allow_local_network: bool,
        allow_test_fixture_loopback: bool,
        cancellation_token: Any = None,
    ) -> BackendNavigationOutput:
        def _do_navigate() -> BackendNavigationOutput:
            pid, page = self._require_active_page_worker()
            self._allow_local_network = allow_local_network
            self._allow_test_fixture_loopback = allow_test_fixture_loopback
            http_status, final_url, title, _ = self._navigate_page_with_guards_worker(
                page,
                page_id=pid,
                url=url,
                action="goto",
                timeout_ms=timeout_ms,
                allow_local_network=allow_local_network,
                allow_test_fixture_loopback=allow_test_fixture_loopback,
                cancellation_token=cancellation_token,
            )
            req_host = (urlsplit(url).hostname or "").lower()
            fin_host = (urlsplit(final_url).hostname or "").lower()
            redirected = bool(final_url.rstrip("/") != url.rstrip("/") or req_host != fin_host)

            self._last_http_status = http_status
            self._last_redirected = redirected

            return BackendNavigationOutput(
                page_id=pid,
                resolved_url=url,
                final_url=final_url,
                page_title=title,
                http_status=http_status,
                redirected=redirected,
            )

        timeout_s = (timeout_ms / 1000.0) + 5.0
        try:
            return self._run_on_worker(_do_navigate, timeout_seconds=timeout_s)
        except TimeoutError as exc:
            raise BrowserNavigationError(
                f"Playwright navigation worker timed out for '{url}'.",
                error_code="BROWSER_NAVIGATION_TIMEOUT",
            ) from exc

    def list_tabs(self) -> BackendTabOperationOutput:
        def _do_list() -> BackendTabOperationOutput:
            if self._closed or self._context is None:
                raise BrowserSessionError(
                    "No active managed browser session.",
                    error_code="BROWSER_SESSION_NOT_ACTIVE",
                )
            tabs = self._build_tab_records_worker()
            warns = tuple(self._popup_warnings)
            self._popup_warnings.clear()
            return BackendTabOperationOutput(
                active_page_id=self._page_id,
                target_page_id=self._page_id,
                tabs=tabs,
                warnings=warns,
            )

        return self._run_on_worker(_do_list, timeout_seconds=5.0)

    def new_tab(
        self,
        *,
        url: str | None = None,
        select: bool = True,
        max_tabs: int = 4,
        timeout_ms: int = 15000,
        allow_local_network: bool = False,
        allow_test_fixture_loopback: bool = False,
        cancellation_token: Any = None,
    ) -> BackendTabOperationOutput:
        def _do_new() -> BackendTabOperationOutput:
            if self._closed or self._context is None:
                raise BrowserSessionError(
                    "No active managed browser session.",
                    error_code="BROWSER_SESSION_NOT_ACTIVE",
                )
            self._max_managed_tabs = max_tabs
            self._allow_local_network = allow_local_network
            self._allow_test_fixture_loopback = allow_test_fixture_loopback
            existing_open = self._build_tab_records_worker()
            if len(existing_open) >= max_tabs:
                raise TabLimitError(
                    f"Managed tab limit ({max_tabs}) reached; close a tab before opening another.",
                    error_code="TAB_LIMIT_REACHED",
                )
            if _is_cancelled(cancellation_token):
                raise BrowserNavigationError("New tab creation cancelled.", error_code="BROWSER_CANCELLED")

            prev_active_id = self._page_id
            prev_active_page = self._page
            self._creating_managed_tab = True
            try:
                new_page = self._context.new_page()
            finally:
                self._creating_managed_tab = False
            new_pid = self._register_page_worker(new_page, opener_page_id=prev_active_id, is_popup=False)
            if url:
                try:
                    self._navigate_page_with_guards_worker(
                        new_page,
                        page_id=new_pid,
                        url=url,
                        action="goto",
                        timeout_ms=timeout_ms,
                        allow_local_network=allow_local_network,
                        allow_test_fixture_loopback=allow_test_fixture_loopback,
                        cancellation_token=cancellation_token,
                    )
                except Exception:
                    try:
                        new_page.close()
                    except Exception:  # noqa: BLE001
                        pass
                    self._pages.pop(new_pid, None)
                    if new_pid in self._page_order:
                        self._page_order.remove(new_pid)
                    raise
            if select:
                self._page_id = new_pid
                self._page = new_page
                try:
                    new_page.bring_to_front()
                except Exception:  # noqa: BLE001
                    pass
            elif prev_active_page is not None and not prev_active_page.is_closed():
                self._page_id = prev_active_id
                self._page = prev_active_page
                try:
                    prev_active_page.bring_to_front()
                except Exception:  # noqa: BLE001
                    pass

            tabs = self._build_tab_records_worker()
            return BackendTabOperationOutput(
                active_page_id=self._page_id,
                target_page_id=new_pid,
                tabs=tabs,
            )

        timeout_s = (timeout_ms / 1000.0) + 5.0
        return self._run_on_worker(_do_new, timeout_seconds=timeout_s)

    def select_tab(self, *, page_id: str) -> BackendTabOperationOutput:
        def _do_select() -> BackendTabOperationOutput:
            pid, page = self._require_active_page_worker(page_id)
            self._page_id = pid
            self._page = page
            try:
                page.bring_to_front()
            except Exception as exc:  # noqa: BLE001
                raise TabError(f"Could not bring tab '{pid}' to front: {exc}", error_code="TAB_NOT_FOUND") from exc
            tabs = self._build_tab_records_worker()
            return BackendTabOperationOutput(
                active_page_id=self._page_id,
                target_page_id=pid,
                tabs=tabs,
            )

        return self._run_on_worker(_do_select, timeout_seconds=5.0)

    def close_tab(self, *, page_id: str, allow_close_last: bool = False) -> BackendTabOperationOutput:
        def _do_close() -> BackendTabOperationOutput:
            pid, page = self._require_active_page_worker(page_id)
            open_tabs = self._build_tab_records_worker()
            if len(open_tabs) <= 1 and not allow_close_last:
                raise TabError(
                    "Cannot close the last remaining managed browser tab; use browser.close to end the session.",
                    error_code="TAB_OPERATION_DISABLED",
                )
            try:
                page.close()
            except Exception as exc:  # noqa: BLE001
                raise TabError(f"Failed closing tab '{pid}': {exc}", error_code="BROWSER_CLEANUP_FAILED") from exc
            if pid in self._page_meta:
                self._page_meta[pid]["closed"] = True
            tabs = self._build_tab_records_worker()
            if tabs:
                if self._page_id == pid or self._page_id not in {t.page_id for t in tabs}:
                    fallback_id = tabs[-1].page_id
                    self._page_id = fallback_id
                    self._page = self._pages[fallback_id]
                    try:
                        self._page.bring_to_front()
                    except Exception:  # noqa: BLE001
                        pass
                tabs = self._build_tab_records_worker()
            return BackendTabOperationOutput(
                active_page_id=self._page_id if tabs else None,
                target_page_id=pid,
                tabs=tabs,
                closed_page_id=pid,
            )

        return self._run_on_worker(_do_close, timeout_seconds=5.0)

    def history_navigate(
        self,
        *,
        direction: str,
        page_id: str | None = None,
        timeout_ms: int = 15000,
        allow_local_network: bool = False,
        allow_test_fixture_loopback: bool = False,
        cancellation_token: Any = None,
    ) -> BackendHistoryOutput:
        def _do_history() -> BackendHistoryOutput:
            pid, page = self._require_active_page_worker(page_id)
            self._allow_local_network = allow_local_network
            self._allow_test_fixture_loopback = allow_test_fixture_loopback
            prev_url = str(page.url or "")
            prev_gen = self._nav_generations.get(pid, 1)
            if direction not in {"back", "forward", "reload"}:
                raise HistoryNavigationError(
                    f"Unsupported history direction '{direction}'.",
                    error_code="HISTORY_NAVIGATION_FAILED",
                )
            http_status, final_url, title, navigated = self._navigate_page_with_guards_worker(
                page,
                page_id=pid,
                url=None,
                action=direction,
                timeout_ms=timeout_ms,
                allow_local_network=allow_local_network,
                allow_test_fixture_loopback=allow_test_fixture_loopback,
                cancellation_token=cancellation_token,
            )
            cur_gen = self._nav_generations.get(pid, prev_gen)
            return BackendHistoryOutput(
                page_id=pid,
                direction=direction,
                previous_url=prev_url,
                current_url=final_url,
                current_title=title,
                previous_generation=prev_gen,
                current_generation=cur_gen,
                navigated=navigated,
                http_status=http_status,
            )

        timeout_s = (timeout_ms / 1000.0) + 5.0
        try:
            return self._run_on_worker(_do_history, timeout_seconds=timeout_s)
        except TimeoutError as exc:
            raise HistoryNavigationError(
                f"History '{direction}' operation timed out after {timeout_ms} ms.",
                error_code="BROWSER_NAVIGATION_TIMEOUT",
            ) from exc

    def _inspect_media_worker(self, page_id: str | None = None) -> BackendMediaInspectionOutput:
        pid, page = self._require_active_page_worker(page_id)
        try:
            raw = page.evaluate(_INSPECT_MEDIA_SCRIPT)
        except Exception as exc:  # noqa: BLE001
            raise BrowserNavigationError(
                f"Failed inspecting media elements on tab '{pid}': {exc}",
                error_code="MEDIA_PLAYER_NOT_FOUND",
            ) from exc
        if not isinstance(raw, dict):
            raw = {}
        gen = self._nav_generations.get(pid, 1)
        return BackendMediaInspectionOutput(
            page_id=pid,
            navigation_generation=gen,
            page_url=str(raw.get("page_url") or page.url or ""),
            page_title=str(raw.get("page_title") or ""),
            url_host=raw.get("url_host"),
            is_youtube_watch=bool(raw.get("is_youtube_watch", False)),
            ad_playing=bool(raw.get("ad_playing", False)),
            fullscreen_active=bool(raw.get("fullscreen_active", False)),
            focused=bool(raw.get("focused", False)),
            player_title=raw.get("player_title"),
            elements=tuple(raw.get("elements") or ()),
        )

    def inspect_media_elements(self, *, page_id: str | None = None) -> BackendMediaInspectionOutput:
        return self._run_on_worker(lambda: self._inspect_media_worker(page_id), timeout_seconds=5.0)

    def execute_media_action(
        self,
        *,
        page_id: str | None = None,
        action: str,
        media_index: int = 0,
        value: float | bool | None = None,
        prefer_selector: str | None = None,
        timeout_ms: int = 5000,
    ) -> BackendMediaActionOutput:
        allowed_actions = {
            "play",
            "pause",
            "set_volume",
            "mute",
            "unmute",
            "seek_to",
            "set_speed",
            "enter_fullscreen",
            "exit_fullscreen",
        }
        allowed_selectors = {
            ".ytp-play-button",
            ".ytp-fullscreen-button",
            ".ytp-mute-button",
            "[data-jarvis-media-control='play']",
            "[data-jarvis-media-control='pause']",
            "[data-jarvis-media-control='fullscreen']",
            "[data-jarvis-media-control='exit-fullscreen']",
            "[data-jarvis-media-control='mute']",
        }
        if action not in allowed_actions:
            raise ValueError(f"Unsupported internal media action: {action!r}")
        if prefer_selector is not None and prefer_selector not in allowed_selectors:
            raise ValueError(f"Unrecognized semantic media selector: {prefer_selector!r}")

        def _do_media() -> BackendMediaActionOutput:
            pid, page = self._require_active_page_worker(page_id)
            method = "html5_dom_api"
            res_dict: dict[str, Any] = {"executed": False, "error_name": None, "error_message": None}

            if prefer_selector is not None:
                try:
                    loc = page.locator(prefer_selector).first
                    if loc.count() > 0 and loc.is_visible():
                        loc.click(timeout=min(timeout_ms, 2500))
                        method = f"semantic_click:{prefer_selector}"
                        res_dict = {"executed": True, "error_name": None, "error_message": None}
                except Exception as exc:  # noqa: BLE001
                    res_dict = {
                        "executed": False,
                        "error_name": "SemanticClickFailed",
                        "error_message": str(exc)[:200],
                    }

            if not res_dict.get("executed"):
                raw = page.evaluate(
                    _EXECUTE_MEDIA_ACTION_SCRIPT,
                    {"index": int(media_index), "action": action, "value": value},
                )
                if isinstance(raw, dict):
                    res_dict = raw
                method = "html5_dom_api"

            inspection = self._inspect_media_worker(pid)
            return BackendMediaActionOutput(
                page_id=pid,
                navigation_generation=inspection.navigation_generation,
                action=action,
                executed=bool(res_dict.get("executed", False)),
                method=method,
                error_name=res_dict.get("error_name"),
                error_message=res_dict.get("error_message"),
                inspection=inspection,
            )

        return self._run_on_worker(_do_media, timeout_seconds=max(5.0, timeout_ms / 1000.0 + 3.0))

    def inspect_page_landmarks(self, *, page_id: str | None = None) -> dict[str, Any]:
        def _do_landmarks() -> dict[str, Any]:
            _pid, page = self._require_active_page_worker(page_id)
            try:
                raw = page.evaluate(_INSPECT_PAGE_LANDMARKS_SCRIPT)
                return dict(raw) if isinstance(raw, dict) else {}
            except Exception:  # noqa: BLE001
                return {}

        return self._run_on_worker(_do_landmarks, timeout_seconds=5.0)

    def extract_search_dom_candidates(self, *, page_id: str | None = None) -> dict[str, Any]:
        def _do_extract() -> dict[str, Any]:
            _pid, page = self._require_active_page_worker(page_id)
            raw = page.evaluate(_EXTRACT_DOM_RESULTS_SCRIPT)
            return dict(raw) if isinstance(raw, dict) else {}

        return self._run_on_worker(_do_extract, timeout_seconds=5.0)

    def observe_page_dom(
        self,
        *,
        script: str,
        options: dict[str, Any],
        page_id: str | None = None,
        timeout_seconds: float = 5.0,
    ) -> dict[str, Any]:
        """Execute fixed trusted read-only DOM extraction on the Playwright owner thread."""
        def _do_observe() -> dict[str, Any]:
            pid, page = self._require_active_page_worker(page_id)
            raw = page.evaluate(script, options)
            out = dict(raw) if isinstance(raw, dict) else {}
            out["page_id"] = pid
            out["page_closed"] = bool(page.is_closed())
            return out

        return self._run_on_worker(_do_observe, timeout_seconds=max(1.0, float(timeout_seconds)))

    def check_browser_element_freshness(
        self,
        *,
        descriptor: Any,
        page_id: str | None = None,
        timeout_seconds: float = 3.0,
    ) -> tuple[int, str | None]:
        """Check live semantic locator uniqueness & WeakMap token without mutating DOM."""
        from jarvis_lite.vision.browser.semantic_locator import check_locator_match_and_token

        def _do_check() -> tuple[int, str | None]:
            _pid, page = self._require_active_page_worker(page_id)
            return check_locator_match_and_token(page, descriptor)

        return self._run_on_worker(_do_check, timeout_seconds=max(1.0, float(timeout_seconds)))

    def set_context_offline(self, offline: bool) -> None:
        """Toggle Playwright BrowserContext network emulation cleanly (used by offline smoke tests)."""
        def _do_offline() -> None:
            if self._closed or self._context is None:
                raise BrowserSessionError(
                    "No active managed browser session.",
                    error_code="BROWSER_SESSION_NOT_ACTIVE",
                )
            self._context.set_offline(bool(offline))

        self._run_on_worker(_do_offline, timeout_seconds=5.0)

    def get_page_info(self) -> BrowserPageInfo:
        def _do_info() -> BrowserPageInfo:
            if self._closed or self._context is None or self._page is None:
                raise BrowserSessionError(
                    "No active managed browser session.",
                    error_code="BROWSER_SESSION_NOT_ACTIVE",
                )
            if self._page.is_closed():
                return BrowserPageInfo(
                    page_id=self._page_id,
                    url=None,
                    title=None,
                    http_status=self._last_http_status,
                    is_closed=True,
                    observed_at=_now_iso(),
                    redirected=self._last_redirected,
                )
            try:
                cur_url = str(self._page.url or "")
                cur_title = str(self._page.title() or "")
            except Exception as exc:
                self._closed = True
                raise BrowserSessionError(
                    f"Managed browser session disconnected: {exc}",
                    error_code="BROWSER_SESSION_DISCONNECTED",
                ) from exc
            return BrowserPageInfo(
                page_id=self._page_id,
                url=cur_url,
                title=cur_title,
                http_status=self._last_http_status,
                is_closed=False,
                observed_at=_now_iso(),
                redirected=self._last_redirected,
            )

        return self._run_on_worker(_do_info, timeout_seconds=5.0)

    def is_connected(self) -> bool:
        if self._closed or self._context is None:
            return False
        try:
            def _probe() -> bool:
                if self._context is None or self._page is None:
                    return False
                _ = list(self._context.pages)
                return not self._page.is_closed()

            return bool(self._run_on_worker(_probe, timeout_seconds=3.0))
        except Exception:  # noqa: BLE001
            self._closed = True
            return False

    def _cleanup_worker_objects(self) -> list[str]:
        warnings: list[str] = []
        if self._context is not None:
            try:
                self._context.close()
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Context close reported warning: {exc}")
            self._context = None
        self._page = None
        self._pages.clear()
        self._page_order.clear()
        self._page_meta.clear()
        self._nav_generations.clear()
        self._popup_warnings.clear()
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Playwright stop reported warning: {exc}")
            self._playwright = None
        self._closed = True
        return warnings

    def close(self) -> tuple[bool, list[str]]:
        warnings: list[str] = []
        if self._thread is not None and self._thread.is_alive():
            try:
                warnings.extend(self._run_on_worker(self._cleanup_worker_objects, timeout_seconds=8.0))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Worker cleanup failed: {exc}")
                self._closed = True
            try:
                self._queue.put(None)
                self._thread.join(timeout=3.0)
            except Exception:  # noqa: BLE001
                pass
            self._thread = None
        else:
            warnings.extend(self._cleanup_worker_objects())
        time.sleep(0.05)
        return len(warnings) == 0, warnings
