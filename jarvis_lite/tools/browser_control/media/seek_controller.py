"""Bounded seek and playback-rate controller for HTML5 and YouTube players."""

from __future__ import annotations

import math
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
from jarvis_lite.tools.browser_control.media.verification import (
    verify_seek_state,
    verify_speed_state,
)


class SeekAndSpeedController:
    """Executes safely bounded seek and playback-speed adjustments."""

    def seek_to(
        self,
        *,
        backend: Any,
        session_id: str | None,
        before: MediaState,
        all_count: int,
        position_seconds: float,
        operation: str = "media.seek_to",
        dry_run: bool = False,
    ) -> MediaActionResult:
        t0 = time.perf_counter()
        if (
            isinstance(position_seconds, bool)
            or not isinstance(position_seconds, (int, float))
            or not math.isfinite(float(position_seconds))
            or float(position_seconds) < 0.0
        ):
            return MediaActionResult(
                status=MediaOperationStatus.FAILED,
                verification_level=MediaVerificationLevel.FAILED,
                operation=operation,
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                error_code="MEDIA_SEEK_INVALID",
                message=f"Seek position must be finite and >= 0 (received {position_seconds!r}).",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        target = float(position_seconds)
        if before.duration_seconds is not None and target > before.duration_seconds:
            target = before.duration_seconds
        target = round(target, 3)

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
                message=f"Dry-run: would seek browser player to {target:.2f}s.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        act_out = backend.execute_media_action(
            page_id=before.page_id,
            action="seek_to",
            media_index=before.media_index,
            value=target,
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
        ok, vlevel, err_code, msg = verify_seek_state(target_seconds=target, after=after)
        return MediaActionResult(
            status=MediaOperationStatus.SUCCESS if ok else MediaOperationStatus.FAILED,
            verification_level=vlevel,
            operation=operation,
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

    def seek_relative(
        self,
        *,
        backend: Any,
        session_id: str | None,
        before: MediaState,
        all_count: int,
        offset_seconds: float,
        dry_run: bool = False,
    ) -> MediaActionResult:
        if (
            isinstance(offset_seconds, bool)
            or not isinstance(offset_seconds, (int, float))
            or not math.isfinite(float(offset_seconds))
            or abs(float(offset_seconds)) > 36000
        ):
            return MediaActionResult(
                status=MediaOperationStatus.FAILED,
                verification_level=MediaVerificationLevel.FAILED,
                operation="media.seek_relative",
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                error_code="MEDIA_SEEK_INVALID",
                message=f"Seek offset out of range (received {offset_seconds!r}).",
            )
        clamped = max(0.0, before.current_time_seconds + float(offset_seconds))
        if before.duration_seconds is not None:
            clamped = min(clamped, before.duration_seconds)
        return self.seek_to(
            backend=backend,
            session_id=session_id,
            before=before,
            all_count=all_count,
            position_seconds=clamped,
            operation="media.seek_relative",
            dry_run=dry_run,
        )

    def set_speed(
        self,
        *,
        backend: Any,
        session_id: str | None,
        before: MediaState,
        all_count: int,
        rate: float,
        min_rate: float = 0.5,
        max_rate: float = 2.0,
        dry_run: bool = False,
    ) -> MediaActionResult:
        t0 = time.perf_counter()
        if (
            isinstance(rate, bool)
            or not isinstance(rate, (int, float))
            or not math.isfinite(float(rate))
            or not (min_rate <= float(rate) <= max_rate)
        ):
            return MediaActionResult(
                status=MediaOperationStatus.FAILED,
                verification_level=MediaVerificationLevel.FAILED,
                operation="media.set_speed",
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                error_code="MEDIA_SPEED_INVALID",
                message=f"Playback rate must be between {min_rate}x and {max_rate}x (received {rate!r}).",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        target = round(float(rate), 2)
        if dry_run:
            return MediaActionResult(
                status=MediaOperationStatus.DRY_RUN,
                verification_level=MediaVerificationLevel.UNVERIFIED,
                operation="media.set_speed",
                session_id=session_id,
                page_id=before.page_id,
                navigation_generation=before.navigation_generation,
                player_count=all_count,
                previous_state=before,
                current_state=before,
                message=f"Dry-run: would set playback speed to {target}x.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        act_out = backend.execute_media_action(
            page_id=before.page_id,
            action="set_speed",
            media_index=before.media_index,
            value=target,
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
        ok, vlevel, err_code, msg = verify_speed_state(target_rate=target, after=after)
        return MediaActionResult(
            status=MediaOperationStatus.SUCCESS if ok else MediaOperationStatus.FAILED,
            verification_level=vlevel,
            operation="media.set_speed",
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
