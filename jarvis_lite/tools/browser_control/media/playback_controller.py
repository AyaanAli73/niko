"""Browser media playback controller (status, play, pause, resume, toggle, progress wait)."""

from __future__ import annotations

import time
from typing import Any

from jarvis_lite.tools.browser_control.errors import BrowserError
from jarvis_lite.tools.browser_control.media.media_detector import resolve_primary_media_target
from jarvis_lite.tools.browser_control.media.models import (
    MediaActionResult,
    MediaOperationStatus,
    MediaState,
    MediaVerificationLevel,
)
from jarvis_lite.tools.browser_control.media.player_adapter import PlayerControlHints
from jarvis_lite.tools.browser_control.media.verification import (
    verify_pause_state,
    verify_playback_progress,
)


def _is_cancelled(token: Any) -> bool:
    if token is None:
        return False
    if hasattr(token, "is_cancelled"):
        return bool(token.is_cancelled())
    if hasattr(token, "is_set"):
        return bool(token.is_set())
    return False


class PlaybackController:
    """Executes inspected play/pause/resume/toggle actions with bounded progress polling."""

    def status(
        self,
        *,
        backend: Any,
        session_id: str | None,
        page_id: str | None,
        media_index: int | None,
        prefer_youtube: bool,
        allow_html5_fallback: bool,
        require_explicit_when_ambiguous: bool,
    ) -> MediaActionResult:
        t0 = time.perf_counter()
        try:
            inspection = backend.inspect_media_elements(page_id=page_id)
            primary, all_cands = resolve_primary_media_target(
                inspection,
                media_index=media_index,
                prefer_youtube=prefer_youtube,
                allow_html5_fallback=allow_html5_fallback,
                require_explicit_when_ambiguous=require_explicit_when_ambiguous,
            )
            return MediaActionResult(
                status=MediaOperationStatus.SUCCESS,
                verification_level=MediaVerificationLevel.OBSERVED_ONLY,
                operation="media.status",
                session_id=session_id,
                page_id=inspection.page_id,
                navigation_generation=inspection.navigation_generation,
                player_count=len(all_cands),
                current_state=primary,
                candidates=all_cands,
                message=(
                    f"{primary.player_kind.value}: state={primary.playback_state.value}, "
                    f"time={primary.current_time_seconds:.2f}s"
                    + (f"/{primary.duration_seconds:.2f}s" if primary.duration_seconds is not None else "")
                    + f", volume={primary.volume_percent}%, muted={primary.muted}, fullscreen={primary.fullscreen}."
                ),
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except BrowserError as exc:
            return MediaActionResult(
                status=MediaOperationStatus.FAILED,
                verification_level=MediaVerificationLevel.FAILED,
                operation="media.status",
                session_id=session_id,
                page_id=page_id,
                navigation_generation=0,
                player_count=0,
                error_code=exc.error_code,
                message=str(exc),
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

    def play(
        self,
        *,
        backend: Any,
        session_id: str | None,
        before: MediaState,
        all_count: int,
        hints: PlayerControlHints,
        verification_window_ms: int,
        poll_interval_ms: int,
        min_progress_delta_seconds: float,
        operation: str = "media.play",
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> MediaActionResult:
        t0 = time.perf_counter()
        if dry_run:
            return MediaActionResult(
                status=MediaOperationStatus.DRY_RUN,
                verification_level=MediaVerificationLevel.UNVERIFIED,
                operation=operation,
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                current_state=before,
                message=f"Dry-run: would start playback via {hints.adapter_name} on tab {before.page_id}.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if before.ad_playing:
            return MediaActionResult(
                status=MediaOperationStatus.PARTIAL,
                verification_level=MediaVerificationLevel.UNVERIFIED,
                operation=operation,
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                current_state=before,
                error_code="MEDIA_AD_PLAYING_WAIT",
                message="YouTube advertisement is currently playing; main video playback not started yet.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if _is_cancelled(cancellation_token):
            return MediaActionResult(
                status=MediaOperationStatus.CANCELLED,
                verification_level=MediaVerificationLevel.UNVERIFIED,
                operation=operation,
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                error_code="MEDIA_OPERATION_CANCELLED",
                message="Media play operation cancelled before execution.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        # Only trigger play if paused/ended or need restart; if already active, skip toggling pause by mistake!
        method = "already_active"
        if before.paused or before.ended:
            act_out = backend.execute_media_action(
                page_id=before.page_id,
                action="play",
                media_index=before.media_index,
                prefer_selector=hints.play_selector,
                timeout_ms=max(2000, verification_window_ms + 2000),
            )
            method = act_out.method
            if not act_out.executed:
                err_code = act_out.error_name if act_out.error_name == "MEDIA_PLAYER_NOT_FOUND" else "MEDIA_PLAY_FAILED"
                cur = None
                if act_out.inspection is not None:
                    try:
                        cur, _ = resolve_primary_media_target(
                            act_out.inspection,
                            media_index=before.media_index,
                            require_explicit_when_ambiguous=False,
                        )
                    except BrowserError:
                        cur = None
                detail = act_out.error_message or "Play execution failed."
                if act_out.error_name == "NotAllowedError":
                    detail = f"Browser autoplay policy blocked programmatic play(): {detail}"
                return MediaActionResult(
                    status=MediaOperationStatus.FAILED,
                    verification_level=MediaVerificationLevel.FAILED,
                    operation=operation,
                    session_id=session_id,
                    page_id=before.page_id,
                    navigation_generation=before.navigation_generation,
                    player_count=all_count,
                    previous_state=before,
                    current_state=cur,
                    control_method=method,
                    error_code=err_code,
                    message=detail,
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

        # Bounded playback verification polling
        deadline = time.perf_counter() + (verification_window_ms / 1000.0)
        sleep_s = max(0.05, min(0.5, poll_interval_ms / 1000.0))
        latest = before
        ok = False
        vlevel = MediaVerificationLevel.UNVERIFIED
        err_code: str | None = None
        delta = 0.0
        verify_msg = ""

        while True:
            if _is_cancelled(cancellation_token):
                return MediaActionResult(
                    status=MediaOperationStatus.CANCELLED,
                    verification_level=MediaVerificationLevel.UNVERIFIED,
                    operation=operation,
                    session_id=session_id,
                    page_id=before.page_id,
                    navigation_generation=before.navigation_generation,
                    player_count=all_count,
                    previous_state=before,
                    current_state=latest,
                    progress_delta_seconds=delta,
                    observed_progress=False,
                    control_method=method,
                    error_code="MEDIA_OPERATION_CANCELLED",
                    message="Media playback verification cancelled via emergency stop / cancellation.",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            insp = backend.inspect_media_elements(page_id=before.page_id)
            try:
                latest, _ = resolve_primary_media_target(
                    insp,
                    media_index=before.media_index,
                    require_explicit_when_ambiguous=False,
                )
            except BrowserError as exc:
                return MediaActionResult(
                    status=MediaOperationStatus.FAILED,
                    verification_level=MediaVerificationLevel.FAILED,
                    operation=operation,
                    session_id=session_id,
                    page_id=before.page_id,
                    navigation_generation=insp.navigation_generation,
                    player_count=0,
                    previous_state=before,
                    control_method=method,
                    error_code=exc.error_code,
                    message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

            ok, vlevel, err_code, delta, verify_msg = verify_playback_progress(
                before=before,
                after=latest,
                min_progress_delta_seconds=min_progress_delta_seconds,
            )
            if ok:
                break
            if err_code in {"MEDIA_AD_PLAYING_WAIT", "TAB_STATE_STALE"} or (latest.paused and before.paused):
                # Allow short delay only when newly requested play hasn't settled on live streams
                if time.perf_counter() >= deadline or err_code in {"MEDIA_AD_PLAYING_WAIT", "TAB_STATE_STALE"}:
                    break
            if time.perf_counter() >= deadline:
                break
            time.sleep(min(sleep_s, max(0.02, deadline - time.perf_counter())))

        status = (
            MediaOperationStatus.SUCCESS
            if ok
            else (
                MediaOperationStatus.PARTIAL
                if vlevel == MediaVerificationLevel.STATE_CHANGED_ONLY or err_code == "MEDIA_AD_PLAYING_WAIT"
                else MediaOperationStatus.FAILED
            )
        )
        return MediaActionResult(
            status=status,
            verification_level=vlevel,
            operation=operation,
            session_id=session_id,
            page_id=before.page_id,
            navigation_generation=latest.navigation_generation,
            player_count=all_count,
            previous_state=before,
            current_state=latest,
            progress_delta_seconds=delta,
            observed_progress=bool(delta >= min_progress_delta_seconds),
            control_method=method,
            error_code=err_code,
            message=verify_msg,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    def pause(
        self,
        *,
        backend: Any,
        session_id: str | None,
        before: MediaState,
        all_count: int,
        hints: PlayerControlHints,
        dry_run: bool = False,
    ) -> MediaActionResult:
        t0 = time.perf_counter()
        if dry_run:
            return MediaActionResult(
                status=MediaOperationStatus.DRY_RUN,
                verification_level=MediaVerificationLevel.UNVERIFIED,
                operation="media.pause",
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                current_state=before,
                message=f"Dry-run: would pause playback on tab {before.page_id}.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if before.paused:
            return MediaActionResult(
                status=MediaOperationStatus.SUCCESS,
                verification_level=MediaVerificationLevel.PLAYBACK_VERIFIED,
                operation="media.pause",
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                current_state=before,
                control_method="already_paused",
                message=f"Media was already paused at {before.current_time_seconds:.2f}s.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        act_out = backend.execute_media_action(
            page_id=before.page_id,
            action="pause",
            media_index=before.media_index,
            prefer_selector=hints.pause_selector,
        )
        after = before
        if act_out.inspection is not None:
            try:
                after, _ = resolve_primary_media_target(
                    act_out.inspection,
                    media_index=before.media_index,
                    require_explicit_when_ambiguous=False,
                )
            except BrowserError:
                pass
        ok, vlevel, err_code, msg = verify_pause_state(after)
        return MediaActionResult(
            status=MediaOperationStatus.SUCCESS if ok else MediaOperationStatus.FAILED,
            verification_level=vlevel,
            operation="media.pause",
            session_id=session_id,
            page_id=before.page_id,
            navigation_generation=after.navigation_generation,
            player_count=all_count,
            previous_state=before,
            current_state=after,
            control_method=act_out.method,
            error_code=err_code,
            message=msg,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
