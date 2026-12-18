"""Unit tests for media state sanitization and playback/fullscreen/volume/seek verification."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.browser_control.media.models import (
    MediaPlayerKind,
    MediaState,
    MediaType,
    MediaVerificationLevel,
    PlaybackState,
    sanitize_media_state,
)
from jarvis_lite.tools.browser_control.media.verification import (
    verify_fullscreen_state,
    verify_pause_state,
    verify_playback_progress,
    verify_seek_state,
    verify_speed_state,
    verify_volume_state,
)


def _make_state(**overrides) -> MediaState:
    base = dict(
        page_id="P1",
        navigation_generation=1,
        media_index=0,
        player_kind=MediaPlayerKind.YOUTUBE,
        media_type=MediaType.VIDEO,
        playback_state=PlaybackState.PLAYING,
        paused=False,
        ended=False,
        seeking=False,
        ready_state=4,
        network_state=1,
        current_time_seconds=10.0,
        duration_seconds=120.0,
        playback_rate=1.0,
        volume_percent=80,
        muted=False,
        fullscreen=False,
        width=640,
        height=360,
        visible=True,
        ad_playing=False,
    )
    base.update(overrides)
    return MediaState(**base)


@pytest.mark.unit
def test_sanitize_media_state_handles_nan_infinity_and_clamps_volume() -> None:
    st = sanitize_media_state(
        {
            "index": 0,
            "tag_name": "video",
            "in_youtube_player": False,
            "current_time_seconds": float("nan"),
            "duration_seconds": float("inf"),
            "playback_rate": float("inf"),
            "volume_percent": 150,
            "paused": True,
            "ready_state": 4,
            "width": 320,
            "height": 180,
            "visible": True,
        },
        page_id="P1",
        navigation_generation=2,
    )
    assert st.current_time_seconds == 0.0
    assert st.duration_seconds is None
    assert st.playback_rate == 1.0
    assert st.volume_percent == 100
    assert st.playback_state == PlaybackState.PAUSED


@pytest.mark.unit
def test_verify_playback_progress_distinguishes_real_progress_buffering_stalled_and_ads() -> None:
    before = _make_state(paused=True, playback_state=PlaybackState.PAUSED, current_time_seconds=10.0)

    # 1. Real advancing playback
    ok_after = _make_state(paused=False, ready_state=4, current_time_seconds=10.5)
    ok, vlevel, err, delta, _ = verify_playback_progress(before=before, after=ok_after)
    assert ok is True
    assert vlevel == MediaVerificationLevel.PLAYBACK_VERIFIED
    assert err is None
    assert delta == pytest.approx(0.5)

    # 2. Ad playing
    ad_after = _make_state(paused=False, ad_playing=True, current_time_seconds=10.8)
    ok_ad, vl_ad, err_ad, _, _ = verify_playback_progress(before=before, after=ad_after)
    assert ok_ad is False
    assert err_ad == "MEDIA_AD_PLAYING_WAIT"
    assert vl_ad == MediaVerificationLevel.UNVERIFIED

    # 3. Buffering without time advance
    buf_after = _make_state(paused=False, ready_state=1, current_time_seconds=10.0)
    ok_b, vl_b, err_b, _, _ = verify_playback_progress(before=before, after=buf_after)
    assert ok_b is False
    assert vl_b == MediaVerificationLevel.STATE_CHANGED_ONLY
    assert err_b == "MEDIA_PROGRESS_NOT_VERIFIED"

    # 4. Stalled playback (unpaused but currentTime did not advance)
    stall_after = _make_state(paused=False, ready_state=4, current_time_seconds=10.05)
    ok_s, vl_s, err_s, _, _ = verify_playback_progress(before=before, after=stall_after, min_progress_delta_seconds=0.25)
    assert ok_s is False
    assert err_s == "MEDIA_PROGRESS_NOT_VERIFIED"

    # 5. Stale navigation generation
    stale_after = _make_state(navigation_generation=2, current_time_seconds=11.0)
    ok_st, _, err_st, _, _ = verify_playback_progress(before=before, after=stale_after)
    assert ok_st is False
    assert err_st == "TAB_STATE_STALE"


@pytest.mark.unit
def test_pause_fullscreen_volume_seek_and_speed_verifiers() -> None:
    p_ok, _, p_err, _ = verify_pause_state(_make_state(paused=True))
    assert p_ok is True and p_err is None
    p_bad, _, p_berr, _ = verify_pause_state(_make_state(paused=False))
    assert p_bad is False and p_berr == "MEDIA_PAUSE_FAILED"

    fs_ok, _, _, _ = verify_fullscreen_state(_make_state(fullscreen=True), expected_fullscreen=True)
    assert fs_ok is True
    fs_bad, _, fs_err, _ = verify_fullscreen_state(_make_state(fullscreen=False), expected_fullscreen=True)
    assert fs_bad is False and fs_err == "MEDIA_FULLSCREEN_FAILED"

    vol_ok, _, _, _ = verify_volume_state(_make_state(volume_percent=40, muted=True), expected_percent=40, expected_muted=True)
    assert vol_ok is True
    vol_bad, _, _, _ = verify_volume_state(_make_state(volume_percent=80), expected_percent=20)
    assert vol_bad is False

    seek_ok, _, _, _ = verify_seek_state(target_seconds=30.0, after=_make_state(current_time_seconds=30.4))
    assert seek_ok is True
    spd_ok, _, _, _ = verify_speed_state(target_rate=1.5, after=_make_state(playback_rate=1.5))
    assert spd_ok is True
