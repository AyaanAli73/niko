"""High-level facade coordinating browser media inspection, adapters, controls, and safety."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from jarvis_lite.tools.browser_control.errors import BrowserError
from jarvis_lite.tools.browser_control.media.fullscreen_controller import FullscreenController
from jarvis_lite.tools.browser_control.media.html5_player import Html5PlayerAdapter
from jarvis_lite.tools.browser_control.media.media_detector import resolve_primary_media_target
from jarvis_lite.tools.browser_control.media.models import (
    MediaActionResult,
    MediaOperationStatus,
    MediaPlayerKind,
    MediaState,
    MediaVerificationLevel,
)
from jarvis_lite.tools.browser_control.media.playback_controller import PlaybackController
from jarvis_lite.tools.browser_control.media.player_adapter import PlayerControlHints
from jarvis_lite.tools.browser_control.media.seek_controller import SeekAndSpeedController
from jarvis_lite.tools.browser_control.media.volume_controller import VolumeController
from jarvis_lite.tools.browser_control.media.youtube_player import YouTubePlayerAdapter
from jarvis_lite.tools.browser_control.models import BrowserSessionStatus

if TYPE_CHECKING:
    from jarvis_lite.tools.browser import BrowserToolService


class BrowserMediaService:
    """Thread-safe coordinator for YouTube and HTML5 browser media operations."""

    def __init__(self, browser_service: BrowserToolService, logger: logging.Logger | None = None) -> None:
        self._browser = browser_service
        self._logger = logger or logging.getLogger("jarvis_lite.browser.media")
        self._playback = PlaybackController()
        self._fullscreen = FullscreenController()
        self._volume = VolumeController()
        self._seek = SeekAndSpeedController()
        self._yt_adapter = YouTubePlayerAdapter()
        self._html5_adapter = Html5PlayerAdapter()

    def _adapter_for(self, state: MediaState, url_host: str | None) -> PlayerControlHints:
        if self._yt_adapter.matches(state.player_kind, url_host) or state.player_kind == MediaPlayerKind.YOUTUBE:
            return self._yt_adapter.get_control_hints(player_kind=state.player_kind, url_host=url_host)
        return self._html5_adapter.get_control_hints(player_kind=state.player_kind, url_host=url_host)

    def _check_enabled(self, operation: str, cfg: Any) -> MediaActionResult | None:
        enabled, msg = self._browser._is_browser_enabled(cfg)
        if not enabled:
            return MediaActionResult(
                status=MediaOperationStatus.BLOCKED,
                verification_level=MediaVerificationLevel.FAILED,
                operation=operation,
                session_id=None,
                page_id=None,
                navigation_generation=0,
                player_count=0,
                error_code="BROWSER_FEATURE_DISABLED",
                message=msg or "Browser automation is disabled.",
            )
        bm = getattr(cfg, "browser_media", None)
        if bm is not None and not bm.enabled:
            return MediaActionResult(
                status=MediaOperationStatus.BLOCKED,
                verification_level=MediaVerificationLevel.FAILED,
                operation=operation,
                session_id=None,
                page_id=None,
                navigation_generation=0,
                player_count=0,
                error_code="FEATURE_DISABLED",
                message="Browser media controls are disabled in '[browser_media]'.",
            )
        if bm is not None and bm.allow_global_keyboard_fallback:
            return MediaActionResult(
                status=MediaOperationStatus.BLOCKED,
                verification_level=MediaVerificationLevel.FAILED,
                operation=operation,
                session_id=None,
                page_id=None,
                navigation_generation=0,
                player_count=0,
                error_code="MEDIA_UNVERIFIED_FOCUS_BLOCKED",
                message="Global keyboard fallback for browser media is forbidden by security policy.",
            )
        return None

    def _prepare_target(
        self,
        *,
        operation: str,
        page_id: str | None = None,
        media_index: int | None = None,
        expected_generation: int | None = None,
    ) -> tuple[Any | None, Any | None, MediaState | None, int, PlayerControlHints | None, Any, MediaActionResult | None]:
        cfg = self._browser._get_config()
        disabled = self._check_enabled(operation, cfg)
        if disabled is not None:
            return None, None, None, 0, None, cfg, disabled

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
                None,
                0,
                None,
                cfg,
                MediaActionResult(
                    status=MediaOperationStatus.FAILED,
                    verification_level=MediaVerificationLevel.FAILED,
                    operation=operation,
                    session_id=snap.session_id,
                    page_id=page_id or snap.active_page_id,
                    navigation_generation=0,
                    player_count=0,
                    error_code=code,
                    message="No active managed browser session; launch and open a media page first.",
                ),
            )

        backend = self._browser._sessions.get_active_backend()
        if backend is None or not hasattr(backend, "inspect_media_elements"):
            return (
                None,
                snap,
                None,
                0,
                None,
                cfg,
                MediaActionResult(
                    status=MediaOperationStatus.FAILED,
                    verification_level=MediaVerificationLevel.FAILED,
                    operation=operation,
                    session_id=snap.session_id,
                    page_id=page_id or snap.active_page_id,
                    navigation_generation=0,
                    player_count=0,
                    error_code="MEDIA_UNSUPPORTED_PLAYER",
                    message="Active browser backend does not support media DOM inspection.",
                ),
            )

        bm = cfg.browser_media
        try:
            inspection = backend.inspect_media_elements(page_id=page_id)
            if expected_generation is not None and inspection.navigation_generation != expected_generation:
                return (
                    None,
                    snap,
                    None,
                    0,
                    None,
                    cfg,
                    MediaActionResult(
                        status=MediaOperationStatus.FAILED,
                        verification_level=MediaVerificationLevel.FAILED,
                        operation=operation,
                        session_id=snap.session_id,
                        page_id=inspection.page_id,
                        navigation_generation=inspection.navigation_generation,
                        player_count=len(inspection.elements),
                        error_code="TAB_STATE_STALE",
                        message="Active tab navigated before executing media control; re-inspect page first.",
                    ),
                )
            primary, all_cands = resolve_primary_media_target(
                inspection,
                media_index=media_index,
                prefer_youtube=bool(bm.prefer_youtube_adapter),
                allow_html5_fallback=bool(bm.allow_html5_fallback),
                require_explicit_when_ambiguous=bool(bm.require_explicit_target_when_ambiguous),
            )
        except BrowserError as exc:
            return (
                None,
                snap,
                None,
                0,
                None,
                cfg,
                MediaActionResult(
                    status=MediaOperationStatus.FAILED,
                    verification_level=MediaVerificationLevel.FAILED,
                    operation=operation,
                    session_id=snap.session_id,
                    page_id=page_id or snap.active_page_id,
                    navigation_generation=0,
                    player_count=0,
                    error_code=exc.error_code,
                    message=str(exc),
                ),
            )

        hints = self._adapter_for(primary, inspection.url_host)
        return backend, snap, primary, len(all_cands), hints, cfg, None

    def _record_state(self, res: MediaActionResult) -> MediaActionResult:
        if res.current_state is not None:
            self._browser._sessions.set_last_media_state(res.current_state.to_dict())
        return res

    def status(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
    ) -> MediaActionResult:
        cfg = self._browser._get_config()
        disabled = self._check_enabled("media.status", cfg)
        if disabled is not None:
            return disabled
        with self._browser._sessions.lock:
            snap = self._browser.status()
            if snap.status != BrowserSessionStatus.RUNNING:
                code = (
                    "BROWSER_SESSION_DISCONNECTED"
                    if snap.status == BrowserSessionStatus.DISCONNECTED
                    else "BROWSER_SESSION_NOT_ACTIVE"
                )
                return MediaActionResult(
                    status=MediaOperationStatus.FAILED,
                    verification_level=MediaVerificationLevel.FAILED,
                    operation="media.status",
                    session_id=snap.session_id,
                    page_id=page_id or snap.active_page_id,
                    navigation_generation=0,
                    player_count=0,
                    error_code=code,
                    message="No active managed browser session.",
                )
            backend = self._browser._sessions.get_active_backend()
            if backend is None or not hasattr(backend, "inspect_media_elements"):
                return MediaActionResult(
                    status=MediaOperationStatus.FAILED,
                    verification_level=MediaVerificationLevel.FAILED,
                    operation="media.status",
                    session_id=snap.session_id,
                    page_id=page_id or snap.active_page_id,
                    navigation_generation=0,
                    player_count=0,
                    error_code="MEDIA_UNSUPPORTED_PLAYER",
                    message="Active backend does not expose media inspection.",
                )
            bm = cfg.browser_media
            res = self._playback.status(
                backend=backend,
                session_id=snap.session_id,
                page_id=page_id,
                media_index=media_index,
                prefer_youtube=bm.prefer_youtube_adapter,
                allow_html5_fallback=bm.allow_html5_fallback,
                require_explicit_when_ambiguous=bm.require_explicit_target_when_ambiguous,
            )
            return self._record_state(res)

    def play(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        expected_generation: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
        operation: str = "media.play",
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, hints, cfg, err = self._prepare_target(
                operation=operation,
                page_id=page_id,
                media_index=media_index,
                expected_generation=expected_generation,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None and hints is not None
            bm = cfg.browser_media
            res = self._playback.play(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                hints=hints,
                verification_window_ms=bm.playback_verification_window_ms,
                poll_interval_ms=bm.playback_poll_interval_ms,
                min_progress_delta_seconds=bm.min_progress_delta_seconds,
                operation=operation,
                dry_run=dry_run,
                cancellation_token=cancellation_token,
            )
            return self._record_state(res)

    def resume(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> MediaActionResult:
        return self.play(
            page_id=page_id,
            media_index=media_index,
            dry_run=dry_run,
            cancellation_token=cancellation_token,
            operation="media.resume",
        )

    def pause(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        expected_generation: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, hints, _cfg, err = self._prepare_target(
                operation="media.pause",
                page_id=page_id,
                media_index=media_index,
                expected_generation=expected_generation,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None and hints is not None
            res = self._playback.pause(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                hints=hints,
                dry_run=dry_run,
            )
            return self._record_state(res)

    def toggle(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> MediaActionResult:
        st_res = self.status(page_id=page_id, media_index=media_index)
        if st_res.status != MediaOperationStatus.SUCCESS or st_res.current_state is None:
            return MediaActionResult(
                status=st_res.status,
                verification_level=st_res.verification_level,
                operation="media.toggle",
                session_id=st_res.session_id,
                page_id=st_res.page_id,
                navigation_generation=st_res.navigation_generation,
                player_count=st_res.player_count,
                error_code=st_res.error_code,
                message=st_res.message,
            )
        if st_res.current_state.paused or st_res.current_state.ended:
            res = self.play(
                page_id=st_res.current_state.page_id,
                media_index=st_res.current_state.media_index,
                dry_run=dry_run,
                cancellation_token=cancellation_token,
                operation="media.toggle",
            )
            return res
        res = self.pause(
            page_id=st_res.current_state.page_id,
            media_index=st_res.current_state.media_index,
            dry_run=dry_run,
        )
        return MediaActionResult(
            status=res.status,
            verification_level=res.verification_level,
            operation="media.toggle",
            session_id=res.session_id,
            page_id=res.page_id,
            navigation_generation=res.navigation_generation,
            player_count=res.player_count,
            previous_state=res.previous_state,
            current_state=res.current_state,
            control_method=res.control_method,
            error_code=res.error_code,
            message=res.message,
            duration_ms=res.duration_ms,
        )

    def enter_fullscreen(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, hints, _cfg, err = self._prepare_target(
                operation="media.enter_fullscreen",
                page_id=page_id,
                media_index=media_index,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None and hints is not None
            res = self._fullscreen.set_fullscreen(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                hints=hints,
                enter=True,
                dry_run=dry_run,
            )
            return self._record_state(res)

    def exit_fullscreen(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, hints, _cfg, err = self._prepare_target(
                operation="media.exit_fullscreen",
                page_id=page_id,
                media_index=media_index,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None and hints is not None
            res = self._fullscreen.set_fullscreen(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                hints=hints,
                enter=False,
                dry_run=dry_run,
            )
            return self._record_state(res)

    def set_volume(
        self,
        *,
        percent: int,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, _hints, _cfg, err = self._prepare_target(
                operation="media.set_volume",
                page_id=page_id,
                media_index=media_index,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None
            res = self._volume.set_volume(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                percent=percent,
                dry_run=dry_run,
            )
            return self._record_state(res)

    def mute(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, _hints, _cfg, err = self._prepare_target(
                operation="media.mute",
                page_id=page_id,
                media_index=media_index,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None
            res = self._volume.set_mute(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                muted=True,
                dry_run=dry_run,
            )
            return self._record_state(res)

    def unmute(
        self,
        *,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, _hints, _cfg, err = self._prepare_target(
                operation="media.unmute",
                page_id=page_id,
                media_index=media_index,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None
            res = self._volume.set_mute(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                muted=False,
                dry_run=dry_run,
            )
            return self._record_state(res)

    def seek_relative(
        self,
        *,
        offset_seconds: float,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, _hints, _cfg, err = self._prepare_target(
                operation="media.seek_relative",
                page_id=page_id,
                media_index=media_index,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None
            res = self._seek.seek_relative(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                offset_seconds=offset_seconds,
                dry_run=dry_run,
            )
            return self._record_state(res)

    def seek_to(
        self,
        *,
        position_seconds: float,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, _hints, _cfg, err = self._prepare_target(
                operation="media.seek_to",
                page_id=page_id,
                media_index=media_index,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None
            res = self._seek.seek_to(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                position_seconds=position_seconds,
                dry_run=dry_run,
            )
            return self._record_state(res)

    def set_speed(
        self,
        *,
        rate: float,
        page_id: str | None = None,
        media_index: int | None = None,
        dry_run: bool = False,
    ) -> MediaActionResult:
        with self._browser._sessions.lock:
            backend, snap, before, count, _hints, cfg, err = self._prepare_target(
                operation="media.set_speed",
                page_id=page_id,
                media_index=media_index,
            )
            if err is not None:
                return err
            assert backend is not None and snap is not None and before is not None
            bm = cfg.browser_media
            res = self._seek.set_speed(
                backend=backend,
                session_id=snap.session_id,
                before=before,
                all_count=count,
                rate=rate,
                min_rate=float(bm.min_playback_rate),
                max_rate=float(bm.max_playback_rate),
                dry_run=dry_run,
            )
            return self._record_state(res)

    def start_and_verify_opened_video(
        self,
        *,
        page_id: str | None = None,
        expected_generation: int | None = None,
        cancellation_token: Any = None,
        wait_for_player_ms: int = 2000,
    ) -> MediaActionResult:
        """Part 3.4 playback-verification bridge ready for Part 3.3 browser.play_result integration."""
        t0 = time.perf_counter()
        deadline = t0 + max(0.2, wait_for_player_ms / 1000.0)
        last_res: MediaActionResult | None = None
        while True:
            last_res = self.play(
                page_id=page_id,
                expected_generation=expected_generation,
                cancellation_token=cancellation_token,
                operation="browser.play_result",
            )
            if (
                last_res.status == MediaOperationStatus.SUCCESS
                or last_res.error_code != "MEDIA_PLAYER_NOT_FOUND"
                or time.perf_counter() >= deadline
            ):
                return last_res
            time.sleep(0.15)
