"""Fullscreen controller using browser Fullscreen API and semantic player buttons."""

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
from jarvis_lite.tools.browser_control.media.verification import verify_fullscreen_state


class FullscreenController:
    """Enters or exits player fullscreen without confusing browser fullscreen with OS window maximize."""

    def set_fullscreen(
        self,
        *,
        backend: Any,
        session_id: str | None,
        before: MediaState,
        all_count: int,
        hints: PlayerControlHints,
        enter: bool,
        dry_run: bool = False,
    ) -> MediaActionResult:
        t0 = time.perf_counter()
        op = "media.enter_fullscreen" if enter else "media.exit_fullscreen"
        if dry_run:
            return MediaActionResult(
                status=MediaOperationStatus.DRY_RUN,
                verification_level=MediaVerificationLevel.UNVERIFIED,
                operation=op,
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                current_state=before,
                message=f"Dry-run: would {'enter' if enter else 'exit'} player fullscreen on tab {before.page_id}.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        if before.fullscreen == enter:
            return MediaActionResult(
                status=MediaOperationStatus.SUCCESS,
                verification_level=MediaVerificationLevel.PLAYBACK_VERIFIED,
                operation=op,
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                current_state=before,
                control_method="already_in_target_state",
                message=f"Player is already in {'fullscreen' if enter else 'windowed'} mode.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        selector = hints.fullscreen_selector if enter else hints.exit_fullscreen_selector
        action = "enter_fullscreen" if enter else "exit_fullscreen"
        act_out = backend.execute_media_action(
            page_id=before.page_id,
            action=action,
            media_index=before.media_index,
            prefer_selector=selector,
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
        ok, vlevel, err_code, msg = verify_fullscreen_state(after, expected_fullscreen=enter)
        if not ok and act_out.error_name == "MEDIA_FULLSCREEN_UNAVAILABLE":
            err_code = "MEDIA_FULLSCREEN_UNAVAILABLE"
        return MediaActionResult(
            status=MediaOperationStatus.SUCCESS if ok else MediaOperationStatus.FAILED,
            verification_level=vlevel,
            operation=op,
            session_id=session_id,
            page_id=before.page_id,
            navigation_generation=after.navigation_generation,
            player_count=all_count,
            previous_state=before,
            current_state=after,
            control_method=act_out.method,
            error_code=err_code,
            message=msg if not act_out.error_message else f"{msg} ({act_out.error_message})",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
