"""Pure verification helpers for browser media playback, fullscreen, volume, seek, and speed."""

from __future__ import annotations

from jarvis_lite.tools.browser_control.media.models import (
    MediaState,
    MediaVerificationLevel,
)


def verify_playback_progress(
    *,
    before: MediaState,
    after: MediaState,
    min_progress_delta_seconds: float = 0.25,
) -> tuple[bool, MediaVerificationLevel, str | None, float, str]:
    """Verify real playback progress rather than merely trusting an un-errored play() call."""
    delta = round(after.current_time_seconds - before.current_time_seconds, 4)

    if after.ad_playing:
        return (
            False,
            MediaVerificationLevel.UNVERIFIED,
            "MEDIA_AD_PLAYING_WAIT",
            max(0.0, delta),
            "YouTube advertisement is currently playing; content video playback is waiting.",
        )

    if after.error:
        return (
            False,
            MediaVerificationLevel.FAILED,
            "MEDIA_PLAY_FAILED",
            max(0.0, delta),
            f"Media player reported error: {after.error}.",
        )

    if after.navigation_generation != before.navigation_generation:
        return (
            False,
            MediaVerificationLevel.FAILED,
            "TAB_STATE_STALE",
            0.0,
            "Tab navigated to a new document while verifying media playback.",
        )

    if not after.paused and not after.ended and after.ready_state >= 2 and delta >= min_progress_delta_seconds:
        return (
            True,
            MediaVerificationLevel.PLAYBACK_VERIFIED,
            None,
            delta,
            f"Playback verified: active and advancing (+{delta:.2f}s at {after.playback_rate}x).",
        )

    # Edge case: playback started near the very end and cleanly reached ended
    if after.ended and delta > 0 and (
        after.duration_seconds is None
        or abs(after.duration_seconds - after.current_time_seconds) <= 0.5
    ):
        return (
            True,
            MediaVerificationLevel.PLAYBACK_VERIFIED,
            None,
            delta,
            f"Playback verified: advanced +{delta:.2f}s to end of media.",
        )

    if not after.paused and after.ready_state < 3:
        return (
            False,
            MediaVerificationLevel.STATE_CHANGED_ONLY,
            "MEDIA_PROGRESS_NOT_VERIFIED",
            max(0.0, delta),
            f"Player exited paused state but remained buffering (readyState={after.ready_state}, delta={delta:.2f}s).",
        )

    if not after.paused:
        return (
            False,
            MediaVerificationLevel.STATE_CHANGED_ONLY,
            "MEDIA_PROGRESS_NOT_VERIFIED",
            max(0.0, delta),
            f"Player exited paused state but currentTime did not advance >= {min_progress_delta_seconds:.2f}s (delta={delta:.2f}s).",
        )

    return (
        False,
        MediaVerificationLevel.FAILED,
        "MEDIA_PLAY_FAILED",
        max(0.0, delta),
        "Media player remained paused after play request.",
    )


def verify_pause_state(after: MediaState) -> tuple[bool, MediaVerificationLevel, str | None, str]:
    """Verify the player actually entered paused (or cleanly ended) state."""
    if after.error:
        return False, MediaVerificationLevel.FAILED, "MEDIA_PAUSE_FAILED", f"Media error: {after.error}."
    if after.paused:
        return (
            True,
            MediaVerificationLevel.PLAYBACK_VERIFIED,
            None,
            f"Media paused at {after.current_time_seconds:.2f}s.",
        )
    return (
        False,
        MediaVerificationLevel.FAILED,
        "MEDIA_PAUSE_FAILED",
        "Media player remained playing after pause request.",
    )


def verify_fullscreen_state(
    after: MediaState,
    *,
    expected_fullscreen: bool,
) -> tuple[bool, MediaVerificationLevel, str | None, str]:
    if after.fullscreen == expected_fullscreen:
        label = "fullscreen" if expected_fullscreen else "windowed"
        return True, MediaVerificationLevel.PLAYBACK_VERIFIED, None, f"Player verified in {label} mode."
    return (
        False,
        MediaVerificationLevel.FAILED,
        "MEDIA_FULLSCREEN_FAILED",
        f"Expected fullscreen={expected_fullscreen}, observed fullscreen={after.fullscreen}.",
    )


def verify_volume_state(
    after: MediaState,
    *,
    expected_percent: int | None = None,
    expected_muted: bool | None = None,
) -> tuple[bool, MediaVerificationLevel, str | None, str]:
    if expected_muted is not None and after.muted != expected_muted:
        return (
            False,
            MediaVerificationLevel.FAILED,
            "OBSERVED_STATE_MISMATCH",
            f"Expected player muted={expected_muted}, observed {after.muted}.",
        )
    if expected_percent is not None and abs(after.volume_percent - expected_percent) > 2:
        return (
            False,
            MediaVerificationLevel.FAILED,
            "OBSERVED_STATE_MISMATCH",
            f"Expected player volume {expected_percent}%, observed {after.volume_percent}%.",
        )
    return (
        True,
        MediaVerificationLevel.PLAYBACK_VERIFIED,
        None,
        f"Browser media audio updated (volume={after.volume_percent}%, muted={after.muted}).",
    )


def verify_seek_state(
    *,
    target_seconds: float,
    after: MediaState,
    tolerance_seconds: float = 2.0,
) -> tuple[bool, MediaVerificationLevel, str | None, str]:
    diff = abs(after.current_time_seconds - target_seconds)
    if diff <= tolerance_seconds:
        return (
            True,
            MediaVerificationLevel.PLAYBACK_VERIFIED,
            None,
            f"Seek verified: currentTime={after.current_time_seconds:.2f}s (target={target_seconds:.2f}s).",
        )
    return (
        False,
        MediaVerificationLevel.STATE_CHANGED_ONLY,
        "MEDIA_PROGRESS_NOT_VERIFIED",
        f"Seek target was {target_seconds:.2f}s, observed {after.current_time_seconds:.2f}s.",
    )


def verify_speed_state(
    *,
    target_rate: float,
    after: MediaState,
) -> tuple[bool, MediaVerificationLevel, str | None, str]:
    if abs(after.playback_rate - target_rate) <= 0.05:
        return (
            True,
            MediaVerificationLevel.PLAYBACK_VERIFIED,
            None,
            f"Playback speed verified at {after.playback_rate}x.",
        )
    return (
        False,
        MediaVerificationLevel.FAILED,
        "OBSERVED_STATE_MISMATCH",
        f"Expected playbackRate {target_rate}x, observed {after.playback_rate}x.",
    )
