"""Unit tests for media target disambiguation, adapters, controllers, and BrowserMediaService."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.discovery import BrowserBackendInfo
from jarvis_lite.tools.browser_control.media.models import (
    MediaOperationStatus,
    MediaPlayerKind,
    MediaVerificationLevel,
)
from tests.fakes_browser_media import FakeMultiTabMediaBackend


def _sample_video(**overrides) -> dict:
    base = {
        "index": 0,
        "tag_name": "video",
        "in_youtube_player": False,
        "in_ad_container": False,
        "visible": True,
        "has_box": True,
        "width": 640,
        "height": 360,
        "paused": True,
        "ended": False,
        "seeking": False,
        "ready_state": 4,
        "network_state": 1,
        "current_time_seconds": 0.0,
        "duration_seconds": 60.0,
        "playback_rate": 1.0,
        "volume_percent": 100,
        "muted": False,
        "fullscreen": False,
        "src_host": "cdn.example.com",
        "has_source": True,
        "title": "Sample Video",
    }
    base.update(overrides)
    return base


def _make_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    mgr = ConfigurationManager(project_root=Path(__file__).resolve().parents[2])
    mgr.load()
    monkeypatch.setattr(
        "jarvis_lite.tools.browser.select_managed_backend",
        lambda **_kw: (
            BrowserBackendInfo(
                browser_id="chrome",
                display_name="Google Chrome",
                channel="chrome",
                executable_path="C:/Chrome/chrome.exe",
                available=True,
                managed_supported=True,
                discovery_source="test",
            ),
            None,
            None,
        ),
    )
    fake = FakeMultiTabMediaBackend()
    svc = BrowserToolService(
        project_root=tmp_path,
        config_manager=mgr,
        backend_factory=lambda: fake,
    )
    svc.launch(headless=True)
    return svc, fake


@pytest.mark.unit
def test_media_play_pause_fullscreen_volume_seek_speed_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    svc, fake = _make_service(tmp_path, monkeypatch)
    fake.set_tab_elements(
        "P1",
        [_sample_video(in_youtube_player=True, src_host="youtube.com")],
        url="https://www.youtube.com/watch?v=abc",
        is_youtube_watch=True,
    )

    st = svc.media_status()
    assert st.status == MediaOperationStatus.SUCCESS
    assert st.current_state and st.current_state.player_kind == MediaPlayerKind.YOUTUBE

    play_r = svc.media_play()
    assert play_r.status == MediaOperationStatus.SUCCESS
    assert play_r.verification_level == MediaVerificationLevel.PLAYBACK_VERIFIED
    assert play_r.observed_progress is True
    assert play_r.control_method == "semantic_click:.ytp-play-button"

    fs_in = svc.media_enter_fullscreen()
    assert fs_in.status == MediaOperationStatus.SUCCESS
    assert fs_in.current_state and fs_in.current_state.fullscreen is True

    fs_out = svc.media_exit_fullscreen()
    assert fs_out.status == MediaOperationStatus.SUCCESS
    assert fs_out.current_state and fs_out.current_state.fullscreen is False

    vol = svc.media_set_volume(percent=45)
    assert vol.status == MediaOperationStatus.SUCCESS and vol.current_state and vol.current_state.volume_percent == 45

    m = svc.media_mute()
    assert m.status == MediaOperationStatus.SUCCESS and m.current_state and m.current_state.muted is True

    um = svc.media_unmute()
    assert um.status == MediaOperationStatus.SUCCESS and um.current_state and um.current_state.muted is False

    sk = svc.media_seek_relative(offset_seconds=15.0)
    assert sk.status == MediaOperationStatus.SUCCESS
    assert sk.current_state and sk.current_state.current_time_seconds >= 15.0

    sp = svc.media_set_speed(rate=1.5)
    assert sp.status == MediaOperationStatus.SUCCESS and sp.current_state and sp.current_state.playback_rate == 1.5

    ps = svc.media_pause()
    assert ps.status == MediaOperationStatus.SUCCESS and ps.current_state and ps.current_state.paused is True
    svc.close()


@pytest.mark.unit
def test_media_detector_ambiguity_hidden_missing_and_bounds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    svc, fake = _make_service(tmp_path, monkeypatch)

    # 1. No media
    fake.set_tab_elements("P1", [], url="https://example.org")
    r_none = svc.media_status()
    assert r_none.status == MediaOperationStatus.FAILED
    assert r_none.error_code == "MEDIA_PLAYER_NOT_FOUND"

    # 2. Hidden elements ignored cleanly; 1 visible + 1 hidden succeeds unambiguously
    fake.set_tab_elements(
        "P1",
        [
            _sample_video(index=0, visible=False, width=0, height=0),
            _sample_video(index=1, visible=True),
        ],
    )
    r_one = svc.media_status()
    assert r_one.status == MediaOperationStatus.SUCCESS
    assert r_one.current_state and r_one.current_state.media_index == 1

    # 3. Multiple visible elements trigger ambiguity unless media_index specified
    fake.set_tab_elements(
        "P1",
        [
            _sample_video(index=0, visible=True),
            _sample_video(index=1, visible=True),
        ],
    )
    r_amb = svc.media_play()
    assert r_amb.status == MediaOperationStatus.FAILED
    assert r_amb.error_code == "MEDIA_TARGET_AMBIGUOUS"

    r_exp = svc.media_play(media_index=1)
    assert r_exp.status == MediaOperationStatus.SUCCESS

    # 4. Out-of-range volume / negative seek / out-of-bounds speed rejected cleanly
    assert svc.media_set_volume(percent=150, media_index=1).error_code == "MEDIA_VOLUME_INVALID"
    assert svc.media_seek_to(position_seconds=-5.0, media_index=1).error_code == "MEDIA_SEEK_INVALID"
    assert svc.media_set_speed(rate=5.0, media_index=1).error_code == "MEDIA_SPEED_INVALID"
    svc.close()


@pytest.mark.unit
def test_media_failure_modes_ad_stalled_autoplay_cancellation_and_part3_3_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc, fake = _make_service(tmp_path, monkeypatch)

    # 1. Ad playing prevents false main video confirmation
    fake.set_tab_elements(
        "P1",
        [_sample_video(in_youtube_player=True, in_ad_container=True)],
        url="https://www.youtube.com/watch?v=xyz",
        is_youtube_watch=True,
        ad_playing=True,
    )
    ad_res = svc.media_play()
    assert ad_res.status == MediaOperationStatus.PARTIAL
    assert ad_res.error_code == "MEDIA_AD_PLAYING_WAIT"

    # 2. Autoplay blocked reported cleanly
    fake.set_tab_elements("P1", [_sample_video()], url="https://example.org/v")
    fake.block_autoplay = True
    ap_res = svc.media_play()
    assert ap_res.status == MediaOperationStatus.FAILED
    assert ap_res.error_code == "MEDIA_PLAY_FAILED"
    fake.block_autoplay = False

    # 3. Stalled clock is STATE_CHANGED_ONLY / FAILED (never PLAYBACK_VERIFIED)
    fake.freeze_progress = True
    st_res = svc.media_play()
    assert st_res.status == MediaOperationStatus.PARTIAL
    assert st_res.error_code == "MEDIA_PROGRESS_NOT_VERIFIED"
    fake.freeze_progress = False

    # 4. Cancellation stops playback request
    cancel = threading.Event()
    cancel.set()
    fake.set_tab_elements("P1", [_sample_video()], url="https://example.org/v")
    c_res = svc.media_play(cancellation_token=cancel)
    assert c_res.status == MediaOperationStatus.CANCELLED
    assert c_res.error_code == "MEDIA_OPERATION_CANCELLED"

    # 5. Part 3.4 integration hook for Part 3.3 browser.play_result works cleanly once opened page exists
    hook_res = svc.browser_media.start_and_verify_opened_video()
    assert hook_res.status == MediaOperationStatus.SUCCESS
    assert hook_res.operation == "browser.play_result"
    assert hook_res.observed_progress is True
    svc.close()
