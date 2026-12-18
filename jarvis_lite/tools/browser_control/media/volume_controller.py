"""Browser player volume and mute controller (isolated from Windows OS endpoint audio)."""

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
from jarvis_lite.tools.browser_control.media.verification import verify_volume_state


class VolumeController:
    """Adjusts or mutes HTML5/YouTube player volume strictly within 0..100."""

    def set_volume(
        self,
        *,
        backend: Any,
        session_id: str | None,
        before: MediaState,
        all_count: int,
        percent: int,
        dry_run: bool = False,
    ) -> MediaActionResult:
        t0 = time.perf_counter()
        if isinstance(percent, bool) or not isinstance(percent, int) or not (0 <= percent <= 100):
            return MediaActionResult(
                status=MediaOperationStatus.FAILED,
                verification_level=MediaVerificationLevel.FAILED,
                operation="media.set_volume",
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                error_code="MEDIA_VOLUME_INVALID",
                message=f"Player volume percent must be an integer between 0 and 100 (received {percent!r}).",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        if dry_run:
            return MediaActionResult(
                status=MediaOperationStatus.DRY_RUN,
                verification_level=MediaVerificationLevel.UNVERIFIED,
                operation="media.set_volume",
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                current_state=before,
                message=f"Dry-run: would set browser player volume to {percent}%.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        act_out = backend.execute_media_action(
            page_id=before.page_id,
            action="set_volume",
            media_index=before.media_index,
            value=percent,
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
        ok, vlevel, err_code, msg = verify_volume_state(after, expected_percent=percent)
        return MediaActionResult(
            status=MediaOperationStatus.SUCCESS if ok else MediaOperationStatus.FAILED,
            verification_level=vlevel,
            operation="media.set_volume",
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

    def set_mute(
        self,
        *,
        backend: Any,
        session_id: str | None,
        before: MediaState,
        all_count: int,
        muted: bool,
        dry_run: bool = False,
    ) -> MediaActionResult:
        t0 = time.perf_counter()
        op = "media.mute" if muted else "media.unmute"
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
                message=f"Dry-run: would {'mute' if muted else 'unmute'} browser player audio.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        act_out = backend.execute_media_action(
            page_id=before.page_id,
            action="mute" if muted else "unmute",
            media_index=before.media_index,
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
        ok, vlevel, err_code, msg = verify_volume_state(after, expected_muted=muted)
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
            message=msg,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
