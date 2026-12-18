"""Semantic DOM result filtering, first eligible video selection, and changed-layout handling."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

from jarvis_lite.tools.browser_control.dom.models import (
    DomExtractionResult,
    ResultKind,
    SearchResultCandidate,
    VideoResultActionResult,
)
from jarvis_lite.tools.browser_control.errors import BrowserError
from jarvis_lite.tools.browser_control.media.models import MediaOperationStatus
from jarvis_lite.tools.browser_control.models import BrowserSessionStatus
from jarvis_lite.tools.browser_control.reliability.models import (
    OperationStage,
    PageStateClassification,
)
from jarvis_lite.tools.browser_control.reliability.page_state_classifier import (
    classify_page_state,
)
from jarvis_lite.tools.browser_control.url_validator import validate_navigation_target

if TYPE_CHECKING:
    from jarvis_lite.tools.browser import BrowserToolService


def _canonical_dedupe_key(url: str) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    path = parts.path.rstrip("/") or "/"
    qs = parse_qs(parts.query)
    if "v" in qs and qs["v"]:
        return f"{host}/watch?v={qs['v'][0]}"
    return f"{host}{path}?{parts.query}" if parts.query else f"{host}{path}"


def filter_extracted_candidates(
    raw_candidates: list[dict[str, Any]],
    *,
    video_only: bool = True,
) -> tuple[tuple[SearchResultCandidate, ...], tuple[SearchResultCandidate, ...]]:
    """Exclude sponsored, hidden, nav chrome, channel-only, duplicate, and unsafe candidates cleanly."""
    seen_keys: set[str] = set()
    eligible: list[SearchResultCandidate] = []
    excluded: list[SearchResultCandidate] = []

    for item in raw_candidates:
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        is_visible = bool(item.get("is_visible", False))
        is_sponsored = bool(item.get("is_sponsored", False))
        raw_kind = str(item.get("kind") or "web").lower()
        strategy = str(item.get("selector_strategy") or "unknown")
        host = (urlsplit(url).hostname or "").lower() or None

        if not is_visible:
            excluded.append(
                SearchResultCandidate(
                    index=None,
                    title=title,
                    url=url,
                    url_host=host,
                    kind=ResultKind.HIDDEN,
                    eligible=False,
                    is_sponsored=is_sponsored,
                    is_visible=False,
                    is_duplicate=False,
                    excluded_reason="hidden_or_zero_size",
                    selector_strategy=strategy,
                )
            )
            continue

        if is_sponsored:
            excluded.append(
                SearchResultCandidate(
                    index=None,
                    title=title,
                    url=url,
                    url_host=host,
                    kind=ResultKind.SPONSORED,
                    eligible=False,
                    is_sponsored=True,
                    is_visible=True,
                    is_duplicate=False,
                    excluded_reason="sponsored_or_ad_result",
                    selector_strategy=strategy,
                )
            )
            continue

        kind = (
            ResultKind.CHANNEL
            if raw_kind == "channel"
            else (
                ResultKind.NAV_CHROME
                if raw_kind == "nav_chrome"
                else (ResultKind.VIDEO if raw_kind == "video" else ResultKind.WEB)
            )
        )
        if kind in {ResultKind.CHANNEL, ResultKind.NAV_CHROME}:
            excluded.append(
                SearchResultCandidate(
                    index=None,
                    title=title,
                    url=url,
                    url_host=host,
                    kind=kind,
                    eligible=False,
                    is_sponsored=False,
                    is_visible=True,
                    is_duplicate=False,
                    excluded_reason="non_video_navigation_or_channel",
                    selector_strategy=strategy,
                )
            )
            continue

        if video_only and kind != ResultKind.VIDEO:
            excluded.append(
                SearchResultCandidate(
                    index=None,
                    title=title,
                    url=url,
                    url_host=host,
                    kind=kind,
                    eligible=False,
                    is_sponsored=False,
                    is_visible=True,
                    is_duplicate=False,
                    excluded_reason="non_video_result",
                    selector_strategy=strategy,
                )
            )
            continue

        dedupe_k = _canonical_dedupe_key(url)
        if dedupe_k in seen_keys:
            excluded.append(
                SearchResultCandidate(
                    index=None,
                    title=title,
                    url=url,
                    url_host=host,
                    kind=kind,
                    eligible=False,
                    is_sponsored=False,
                    is_visible=True,
                    is_duplicate=True,
                    excluded_reason="duplicate_candidate",
                    selector_strategy=strategy,
                )
            )
            continue

        seen_keys.add(dedupe_k)
        eligible.append(
            SearchResultCandidate(
                index=len(eligible) + 1,
                title=title or f"Result {len(eligible) + 1}",
                url=url,
                url_host=host,
                kind=kind,
                eligible=True,
                is_sponsored=False,
                is_visible=True,
                is_duplicate=False,
                excluded_reason=None,
                selector_strategy=strategy,
            )
        )

    return tuple(eligible), tuple(excluded)


class BrowserDomService:
    """Safe search-result inspection and unambiguous video selection integrated with Part 3.4 & 3.5."""

    def __init__(self, browser_service: BrowserToolService, logger: logging.Logger | None = None) -> None:
        self._browser = browser_service
        self._logger = logger or logging.getLogger("jarvis_lite.browser.dom")

    def inspect_search_results(
        self,
        *,
        page_id: str | None = None,
        video_only: bool = True,
    ) -> DomExtractionResult:
        cfg = self._browser._get_config()
        enabled, msg = self._browser._is_browser_enabled(cfg)
        if not enabled:
            return DomExtractionResult(
                status="FAILED",
                page_id=page_id or "",
                navigation_generation=0,
                page_url="",
                page_title="",
                page_state=PageStateClassification.UNKNOWN,
                layout_matched=False,
                selector_strategy=None,
                eligible_candidates=(),
                excluded_candidates=(),
                error_code="BROWSER_FEATURE_DISABLED",
                message=msg or "Browser automation disabled.",
            )

        with self._browser._sessions.lock:
            snap = self._browser.status()
            if snap.status != BrowserSessionStatus.RUNNING:
                return DomExtractionResult(
                    status="FAILED",
                    page_id=page_id or "",
                    navigation_generation=0,
                    page_url="",
                    page_title="",
                    page_state=PageStateClassification.UNKNOWN,
                    layout_matched=False,
                    selector_strategy=None,
                    eligible_candidates=(),
                    excluded_candidates=(),
                    error_code="BROWSER_DISCONNECTED" if snap.status.name == "DISCONNECTED" else "BROWSER_SESSION_NOT_ACTIVE",
                    message="Managed browser session is not running.",
                )
            backend = self._browser._sessions.get_active_backend()
            if backend is None or not hasattr(backend, "extract_search_dom_candidates"):
                return DomExtractionResult(
                    status="FAILED",
                    page_id=page_id or (snap.active_page_id or ""),
                    navigation_generation=self._browser._sessions.get_navigation_generation(),
                    page_url=snap.current_url or "",
                    page_title=snap.current_title or "",
                    page_state=PageStateClassification.UNKNOWN,
                    layout_matched=False,
                    selector_strategy=None,
                    eligible_candidates=(),
                    excluded_candidates=(),
                    error_code="BROWSER_DRIVER_UNAVAILABLE",
                    message="Active backend does not support DOM result extraction.",
                )

            pinfo = backend.get_page_info()
            landmarks = backend.inspect_page_landmarks(page_id=page_id or pinfo.page_id) if hasattr(backend, "inspect_page_landmarks") else {}
            gen = self._browser._sessions.get_navigation_generation()
            if hasattr(backend, "list_tabs"):
                try:
                    t_out = backend.list_tabs()
                    for t in t_out.tabs:
                        if t.page_id == (page_id or pinfo.page_id):
                            gen = t.navigation_generation
                            break
                except BrowserError:
                    pass

            pstate = classify_page_state(
                url=pinfo.url,
                title=pinfo.title,
                http_status=pinfo.http_status,
                landmarks=landmarks,
            )
            if pstate in {
                PageStateClassification.LOGIN_REQUIRED,
                PageStateClassification.CONSENT_REQUIRED,
                PageStateClassification.CAPTCHA_OR_CHALLENGE,
                PageStateClassification.RATE_LIMITED,
                PageStateClassification.ACCESS_FORBIDDEN,
            }:
                return DomExtractionResult(
                    status="USER_ATTENTION_REQUIRED",
                    page_id=page_id or (pinfo.page_id or "P1"),
                    navigation_generation=gen,
                    page_url=pinfo.url or "",
                    page_title=pinfo.title or "",
                    page_state=pstate,
                    layout_matched=False,
                    selector_strategy=None,
                    eligible_candidates=(),
                    excluded_candidates=(),
                    error_code=pstate.value,
                    message=f"Page blocked/gated by {pstate.value}; manual user attention required.",
                )

            if pstate == PageStateClassification.EMPTY_RESULTS_CONFIRMED:
                return DomExtractionResult(
                    status="EMPTY",
                    page_id=page_id or (pinfo.page_id or "P1"),
                    navigation_generation=gen,
                    page_url=pinfo.url or "",
                    page_title=pinfo.title or "",
                    page_state=pstate,
                    layout_matched=True,
                    selector_strategy="empty_results_marker",
                    eligible_candidates=(),
                    excluded_candidates=(),
                    error_code="EMPTY_RESULTS_CONFIRMED",
                    message="Search confirmed zero results returned for this query.",
                )

            raw = backend.extract_search_dom_candidates(page_id=page_id or pinfo.page_id)
            layout_matched = bool(raw.get("layout_matched", False))
            if not layout_matched or pstate == PageStateClassification.LAYOUT_UNRECOGNIZED:
                return DomExtractionResult(
                    status="LAYOUT_UNRECOGNIZED",
                    page_id=page_id or (pinfo.page_id or "P1"),
                    navigation_generation=gen,
                    page_url=str(raw.get("page_url") or pinfo.url or ""),
                    page_title=str(raw.get("page_title") or pinfo.title or ""),
                    page_state=PageStateClassification.LAYOUT_UNRECOGNIZED,
                    layout_matched=False,
                    selector_strategy=None,
                    eligible_candidates=(),
                    excluded_candidates=(),
                    error_code="DOM_LAYOUT_UNRECOGNIZED",
                    message="Page layout did not match supported search result containers; no arbitrary link selected.",
                )

            elig, excl = filter_extracted_candidates(list(raw.get("candidates") or ()), video_only=video_only)
            if not elig:
                return DomExtractionResult(
                    status="EMPTY",
                    page_id=page_id or (pinfo.page_id or "P1"),
                    navigation_generation=gen,
                    page_url=str(raw.get("page_url") or pinfo.url or ""),
                    page_title=str(raw.get("page_title") or pinfo.title or ""),
                    page_state=PageStateClassification.SUPPORTED_SEARCH_PAGE,
                    layout_matched=True,
                    selector_strategy=raw.get("selector_strategy"),
                    eligible_candidates=(),
                    excluded_candidates=excl,
                    error_code="NO_ELIGIBLE_RESULTS",
                    message="Recognized search layout, but no unambiguous eligible result remained after filtering ads/non-video items.",
                )

            return DomExtractionResult(
                status="SUCCESS",
                page_id=page_id or (pinfo.page_id or "P1"),
                navigation_generation=gen,
                page_url=str(raw.get("page_url") or pinfo.url or ""),
                page_title=str(raw.get("page_title") or pinfo.title or ""),
                page_state=PageStateClassification.SUPPORTED_SEARCH_PAGE,
                layout_matched=True,
                selector_strategy=raw.get("selector_strategy"),
                eligible_candidates=elig,
                excluded_candidates=excl,
                message=f"Extracted {len(elig)} eligible result(s) via strategy '{raw.get('selector_strategy')}'.",
            )

    def _open_or_play_result(
        self,
        *,
        index: int = 1,
        play_video: bool,
        page_id: str | None = None,
        expected_generation: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> VideoResultActionResult:
        t0 = time.perf_counter()
        op_name = "browser.play_result" if play_video else "browser.open_video_result"
        if isinstance(index, bool) or not isinstance(index, int) or index < 1:
            return VideoResultActionResult(
                status="FAILED",
                operation=op_name,
                destination_verified=False,
                playback_verified=False,
                session_id=None,
                page_id=page_id,
                error_code="INVALID_ARGUMENT",
                message=f"Result index must be >= 1 (received {index!r}).",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        cfg = self._browser._get_config()
        dom = self.inspect_search_results(page_id=page_id, video_only=True)
        snap = self._browser.status()
        if dom.status != "SUCCESS":
            return VideoResultActionResult(
                status="FAILED" if dom.error_code != "DOM_LAYOUT_UNRECOGNIZED" else "BLOCKED",
                operation=op_name,
                destination_verified=False,
                playback_verified=False,
                session_id=snap.session_id,
                page_id=dom.page_id,
                error_code=dom.error_code or "NO_ELIGIBLE_RESULTS",
                message=dom.message,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if expected_generation is not None and dom.navigation_generation != expected_generation:
            return VideoResultActionResult(
                status="FAILED",
                operation=op_name,
                destination_verified=False,
                playback_verified=False,
                session_id=snap.session_id,
                page_id=dom.page_id,
                error_code="RESULT_STALE",
                message="Search results page navigated before result selection.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if index > len(dom.eligible_candidates):
            return VideoResultActionResult(
                status="FAILED",
                operation=op_name,
                destination_verified=False,
                playback_verified=False,
                session_id=snap.session_id,
                page_id=dom.page_id,
                error_code="NO_ELIGIBLE_RESULTS",
                message=f"Requested result index {index}, but only {len(dom.eligible_candidates)} eligible video result(s) exist.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        chosen = dom.eligible_candidates[index - 1]
        vcheck = validate_navigation_target(
            chosen.url,
            allow_local_network=bool(getattr(cfg.browser, "allow_local_network_targets", False)),
            allow_test_fixture_loopback=self._browser._allow_test_fixture_loopback,
        )
        if not vcheck.valid or not vcheck.normalized_url:
            return VideoResultActionResult(
                status="BLOCKED",
                operation=op_name,
                destination_verified=False,
                playback_verified=False,
                session_id=snap.session_id,
                page_id=dom.page_id,
                selected_candidate=chosen,
                error_code=vcheck.error_code or "BROWSER_BLOCKED_TARGET",
                message=vcheck.message or "Candidate destination blocked by URL safety policy.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if dry_run:
            return VideoResultActionResult(
                status="DRY_RUN",
                operation=op_name,
                destination_verified=False,
                playback_verified=False,
                session_id=snap.session_id,
                page_id=dom.page_id,
                selected_candidate=chosen,
                destination_url=vcheck.normalized_url,
                message=f"Dry-run: would open eligible video #{chosen.index} '{chosen.title}' and {'start playback' if play_video else 'verify destination'}.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        nav_res = self._browser.navigate(
            vcheck.normalized_url,
            auto_launch=False,
            cancellation_token=cancellation_token,
        )
        if nav_res.status.name != "SUCCESS":
            return VideoResultActionResult(
                status="CANCELLED" if nav_res.status.name == "CANCELLED" else "FAILED",
                operation=op_name,
                destination_verified=False,
                playback_verified=False,
                session_id=snap.session_id,
                page_id=nav_res.page_id or dom.page_id,
                selected_candidate=chosen,
                destination_url=nav_res.final_url,
                destination_title=nav_res.page_title,
                http_status=nav_res.http_status,
                error_code=nav_res.error_code or "BROWSER_NAVIGATION_FAILED",
                message=nav_res.message,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        partial = {
            "video_page_opened": True,
            "destination_verified": True,
            "playback_verified": False,
            "stage": OperationStage.NAVIGATION_OBSERVED.value,
        }

        if not play_video:
            return VideoResultActionResult(
                status="SUCCESS",
                operation=op_name,
                destination_verified=True,
                playback_verified=False,
                session_id=snap.session_id,
                page_id=nav_res.page_id or dom.page_id,
                selected_candidate=chosen,
                destination_url=nav_res.final_url,
                destination_title=nav_res.page_title,
                http_status=nav_res.http_status,
                partial_state=partial,
                message=f"Opened and verified video destination '{nav_res.page_title or chosen.title}'.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        media_res = self._browser.browser_media.start_and_verify_opened_video(
            page_id=nav_res.page_id or dom.page_id,
            cancellation_token=cancellation_token,
            wait_for_player_ms=1500,
        )
        if media_res.status == MediaOperationStatus.SUCCESS:
            partial["playback_verified"] = True
            return VideoResultActionResult(
                status="SUCCESS",
                operation=op_name,
                destination_verified=True,
                playback_verified=True,
                session_id=snap.session_id,
                page_id=nav_res.page_id or dom.page_id,
                selected_candidate=chosen,
                destination_url=nav_res.final_url,
                destination_title=nav_res.page_title,
                http_status=nav_res.http_status,
                media_state=media_res.current_state.to_dict() if media_res.current_state else None,
                partial_state=partial,
                message=f"Opened video '{nav_res.page_title or chosen.title}' and verified playback progress.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        # Preserve verified opened destination honestly when playback fails/buffers/is unavailable!
        err_code = (
            "CONTENT_UNAVAILABLE"
            if media_res.error_code == "MEDIA_PLAYER_NOT_FOUND"
            else "VIDEO_PAGE_OPENED_PLAYBACK_PENDING"
        )
        return VideoResultActionResult(
            status="PARTIAL",
            operation=op_name,
            destination_verified=True,
            playback_verified=False,
            session_id=snap.session_id,
            page_id=nav_res.page_id or dom.page_id,
            selected_candidate=chosen,
            destination_url=nav_res.final_url,
            destination_title=nav_res.page_title,
            http_status=nav_res.http_status,
            media_state=media_res.current_state.to_dict() if media_res.current_state else None,
            partial_state=partial,
            error_code=err_code,
            message=(
                f"Opened video page '{nav_res.page_title or chosen.title}', "
                f"lekin playback verify nahi hua ({media_res.message})."
            ),
            warnings=(media_res.message,),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    def open_video_result(
        self,
        *,
        index: int = 1,
        page_id: str | None = None,
        expected_generation: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> VideoResultActionResult:
        return self._open_or_play_result(
            index=index,
            play_video=False,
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
        return self._open_or_play_result(
            index=index,
            play_video=True,
            page_id=page_id,
            expected_generation=expected_generation,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
        )
