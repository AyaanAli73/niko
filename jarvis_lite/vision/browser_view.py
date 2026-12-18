"""Public Part 8.2 managed browser DOM observation facade (strictly read-only)."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.browser_control.models import BrowserSessionStatus
from jarvis_lite.tools.browser_control.playwright_backend import PlaywrightBrowserBackend
from jarvis_lite.vision.browser import (
    BOUNDED_DOM_EXTRACT_JS,
    BrowserControlRole,
    BrowserElementObservation,
    BrowserObservation,
    BrowserReferenceStore,
    build_elements_from_raw,
    compute_document_identity,
    is_restricted_browser_url,
    sanitize_browser_url,
    sanitize_web_text,
)
from jarvis_lite.vision.models import ObservationStatus, PrivacyClassification


class BrowserObservationService:
    """Observes the active page inside JARVIS's existing managed Playwright browser."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        browser_service: Any = None,
    ) -> None:
        self._config = config
        self._browser_service = browser_service
        self._store = BrowserReferenceStore(
            max_observations_per_session=config.screen.uia.max_observations_per_session
        )

    def attach_browser_service(self, browser_service: Any) -> None:
        self._browser_service = browser_service

    @property
    def store(self) -> BrowserReferenceStore:
        return self._store

    def _get_session_and_backend(self) -> tuple[Any, Any]:
        if self._browser_service is None:
            return None, None
        sm = (
            getattr(self._browser_service, "session_manager", None)
            or getattr(self._browser_service, "_sessions", None)
            or getattr(self._browser_service, "_session", None)
        )
        if sm is None:
            return None, None
        snap = sm.get_snapshot() if hasattr(sm, "get_snapshot") else None
        backend = getattr(sm, "_backend", None)
        return snap, backend

    def observe_current_page(
        self,
        *,
        session_id: str = "default",
        request_id: str = "",
        max_elements: int | None = None,
        cancel_event: threading.Event | None = None,
        require_enabled: bool = True,
    ) -> BrowserObservation:
        obs_id = f"bobs_{uuid.uuid4().hex[:10]}"
        req_id = request_id or f"req_{uuid.uuid4().hex[:8]}"
        scr = self._config.screen
        b_cfg = scr.browser

        if require_enabled and (not scr.enabled or not b_cfg.enabled):
            return BrowserObservation(
                observation_id=obs_id,
                session_id=session_id,
                request_id=req_id,
                status=ObservationStatus.OBSERVATION_DISABLED,
                error_code="OBSERVATION_DISABLED",
                error_message="Browser observation is disabled ([screen].enabled and [screen.browser].enabled must be true).",
            )
        if cancel_event is not None and cancel_event.is_set():
            return BrowserObservation(
                observation_id=obs_id,
                session_id=session_id,
                request_id=req_id,
                status=ObservationStatus.CANCELLED,
                error_code="CANCELLED",
                error_message="Browser observation cancelled before execution.",
            )

        snap, backend = self._get_session_and_backend()
        if snap is None or snap.status != BrowserSessionStatus.RUNNING or not isinstance(backend, PlaywrightBrowserBackend):
            return BrowserObservation(
                observation_id=obs_id,
                session_id=session_id,
                request_id=req_id,
                status=ObservationStatus.TARGET_UNAVAILABLE,
                error_code="TARGET_UNAVAILABLE",
                error_message="No active JARVIS-managed Playwright browser session is running.",
            )

        eff_max_el = min(int(max_elements or b_cfg.max_elements), 200)
        opts = {
            "max_dom_depth": b_cfg.max_dom_depth,
            "max_visited_nodes": b_cfg.max_visited_nodes,
            "max_elements": eff_max_el,
            "max_headings": b_cfg.max_headings,
            "max_links": b_cfg.max_links,
            "max_text_per_region": b_cfg.max_text_per_region,
        }
        try:
            raw = backend.observe_page_dom(
                script=BOUNDED_DOM_EXTRACT_JS,
                options=opts,
                page_id=snap.active_page_id,
                timeout_seconds=float(b_cfg.observation_timeout_seconds),
            )
        except Exception as exc:  # noqa: BLE001
            return BrowserObservation(
                observation_id=obs_id,
                session_id=session_id,
                request_id=req_id,
                status=ObservationStatus.PROVIDER_UNRESPONSIVE,
                managed_browser_session_id=snap.session_id or "",
                page_id=snap.active_page_id or "",
                error_code="PROVIDER_UNRESPONSIVE",
                error_message=f"Managed browser DOM observation failed: {exc}",
            )

        if cancel_event is not None and cancel_event.is_set():
            return BrowserObservation(
                observation_id=obs_id,
                session_id=session_id,
                request_id=req_id,
                status=ObservationStatus.CANCELLED,
                error_code="CANCELLED",
                error_message="Browser observation cancelled after extraction.",
            )

        raw_url = str(raw.get("url", ""))
        restricted, rej_reason = is_restricted_browser_url(raw_url)
        if restricted:
            return BrowserObservation(
                observation_id=obs_id,
                session_id=session_id,
                request_id=req_id,
                status=ObservationStatus.PROTECTED_TARGET,
                managed_browser_session_id=snap.session_id or "",
                page_id=str(raw.get("page_id", snap.active_page_id or "")),
                error_code="PROTECTED_TARGET",
                error_message=rej_reason,
            )

        sanitized_url, origin = sanitize_browser_url(raw_url)
        doc_id = compute_document_identity(raw)
        now_dt = datetime.now(timezone.utc)
        obs_at = now_dt.isoformat(timespec="seconds")
        exp_at = (now_dt + timedelta(seconds=int(b_cfg.observation_ttl_seconds))).isoformat(timespec="seconds")
        page_id = str(raw.get("page_id", snap.active_page_id or ""))
        nav_gen = int(getattr(snap, "navigation_generation", 0) or 0)

        elements, redacted_cnt, trunc = build_elements_from_raw(
            raw,
            cfg=b_cfg,
            trusted_session_id=session_id,
            browser_session_id=snap.session_id or "",
            page_id=page_id,
            nav_generation=nav_gen,
            document_identity=doc_id,
            observation_id=obs_id,
            expires_at=exp_at,
        )

        # Reuse Phase 03 search result snapshot if present on BrowserToolService
        search_items: list[dict[str, Any]] = []
        dom_svc = getattr(self._browser_service, "_dom_service", None) or getattr(self._browser_service, "dom_service", None)
        if dom_svc is not None and hasattr(dom_svc, "last_extraction"):
            last_ext = dom_svc.last_extraction
            if last_ext is not None and getattr(last_ext, "eligible_results", None):
                for cand in last_ext.eligible_results[:10]:
                    s_url, _ = sanitize_browser_url(getattr(cand, "url", ""))
                    search_items.append(
                        {
                            "index": getattr(cand, "index", None),
                            "title": sanitize_web_text(str(getattr(cand, "title", "")), privacy=PrivacyClassification.PUBLIC_CHROME, max_chars=180),
                            "url_host": getattr(cand, "url_host", None),
                            "safe_destination": s_url,
                        }
                    )

        safe_title = sanitize_web_text(str(raw.get("title", "")), privacy=PrivacyClassification.PUBLIC_CHROME, max_chars=160)
        status = ObservationStatus.PARTIALLY_OBSERVED if trunc else ObservationStatus.OBSERVED
        obs = BrowserObservation(
            observation_id=obs_id,
            session_id=session_id,
            request_id=req_id,
            status=status,
            managed_browser_session_id=snap.session_id or "",
            page_id=page_id,
            navigation_generation=nav_gen,
            document_identity=doc_id,
            safe_title=safe_title,
            sanitized_url=sanitized_url,
            origin=origin,
            viewport_width=int(raw.get("viewport_width", 0) or 0),
            viewport_height=int(raw.get("viewport_height", 0) or 0),
            foreground_state="unknown_os_foreground",
            observed_at=obs_at,
            expires_at=exp_at,
            elements=elements,
            search_results=tuple(search_items),
            visited_node_count=int(raw.get("visited_nodes", 0) or 0),
            retained_element_count=len(elements),
            redacted_element_count=redacted_cnt,
            complete=(len(trunc) == 0),
            truncation_reasons=trunc,
        )
        self._store.register_observation(obs)
        return obs

    def list_elements(
        self,
        *,
        session_id: str = "default",
        role: str | None = None,
    ) -> tuple[BrowserObservation | None, list[BrowserElementObservation]]:
        obs = self._store.get_latest(session_id)
        if obs is None:
            return None, []
        items = list(obs.elements)
        if role:
            r_up = role.strip().upper()
            if r_up in BrowserControlRole.__members__:
                items = [e for e in items if e.role.value == r_up]
        return obs, items

    def inspect_element(
        self,
        *,
        session_id: str = "default",
        element_reference: str,
        revalidate_live: bool = True,
    ) -> tuple[bool, ObservationStatus, BrowserElementObservation | None, str]:
        snap, backend = self._get_session_and_backend()
        cur_bsess = getattr(snap, "session_id", None) if snap else None
        cur_pid = getattr(snap, "active_page_id", None) if snap else None
        cur_ngen = getattr(snap, "navigation_generation", None) if snap else None

        ok, st, el, msg = self._store.resolve(
            session_id=session_id,
            element_reference=element_reference,
            current_browser_session_id=cur_bsess if revalidate_live else None,
            current_page_id=cur_pid if revalidate_live else None,
            current_navigation_generation=cur_ngen if revalidate_live else None,
        )
        if not ok or el is None:
            return ok, st, el, msg

        if revalidate_live and isinstance(backend, PlaywrightBrowserBackend):
            try:
                cnt, tok = backend.check_browser_element_freshness(
                    descriptor=el.locator_descriptor,
                    page_id=cur_pid,
                )
                return self._store.resolve(
                    session_id=session_id,
                    element_reference=element_reference,
                    current_browser_session_id=cur_bsess,
                    current_page_id=cur_pid,
                    current_navigation_generation=cur_ngen,
                    live_match_count=cnt,
                    live_dom_node_token=tok,
                )
            except Exception as exc:  # noqa: BLE001
                return False, ObservationStatus.PROVIDER_UNRESPONSIVE, None, f"Live freshness check failed: {exc}"
        return ok, st, el, msg

    def clear_context(self, *, session_id: str | None = None) -> dict[str, int]:
        if session_id:
            return self._store.clear_session(session_id)
        return self._store.clear_all()

    def get_status(self) -> dict[str, Any]:
        snap, backend = self._get_session_and_backend()
        return {
            "enabled": self._config.screen.enabled and self._config.screen.browser.enabled,
            "master_screen_enabled": self._config.screen.enabled,
            "browser_observation_enabled": self._config.screen.browser.enabled,
            "observation_only": self._config.screen.browser.observation_only,
            "managed_browser_running": bool(snap is not None and snap.status == BrowserSessionStatus.RUNNING),
            "playwright_backend_active": isinstance(backend, PlaywrightBrowserBackend),
            "store": self._store.stats(),
        }

    def shutdown(self) -> None:
        self._store.clear_all()
