"""Real-browser opt-in offline smoke test for Part 3.4 HTML5 media playback, fullscreen, volume, seek, and speed."""

from __future__ import annotations

import argparse
import json
import time
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.media.models import (
    MediaOperationStatus,
    MediaVerificationLevel,
)
from jarvis_lite.tools.browser_control.models import BrowserNavigationStatus
from tests.fixtures.browser.media_fixture_server import MediaAndTabsFixtureServer


def run_media_smoke(*, headless: bool = True) -> dict[str, Any]:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    mgr.load()
    svc = BrowserToolService(
        project_root=root,
        config_manager=mgr,
        allow_test_fixture_loopback=True,
    )
    steps: dict[str, Any] = {}
    with MediaAndTabsFixtureServer() as srv:
        try:
            launch = svc.launch(headless=headless, profile_mode="ephemeral")
            steps["launch"] = launch.to_dict()
            assert launch.status == BrowserNavigationStatus.SUCCESS, launch.message

            nav = svc.navigate(f"{srv.base_url}/media_player.html", auto_launch=False)
            steps["navigate"] = nav.to_dict()
            assert nav.status == BrowserNavigationStatus.SUCCESS, nav.message
            time.sleep(0.25)

            st = svc.media_status()
            steps["status_initial"] = st.to_dict()
            assert st.status == MediaOperationStatus.SUCCESS and st.current_state is not None, st.message
            assert st.current_state.paused is True

            play_res = svc.media_play()
            steps["play"] = play_res.to_dict()
            assert play_res.status == MediaOperationStatus.SUCCESS, play_res.message
            assert play_res.verification_level == MediaVerificationLevel.PLAYBACK_VERIFIED
            assert play_res.observed_progress is True

            fs_in = svc.media_enter_fullscreen()
            steps["enter_fullscreen"] = fs_in.to_dict()
            assert fs_in.status == MediaOperationStatus.SUCCESS and fs_in.current_state and fs_in.current_state.fullscreen

            fs_out = svc.media_exit_fullscreen()
            steps["exit_fullscreen"] = fs_out.to_dict()
            assert fs_out.status == MediaOperationStatus.SUCCESS and fs_out.current_state and not fs_out.current_state.fullscreen

            vol = svc.media_set_volume(percent=35)
            steps["set_volume"] = vol.to_dict()
            assert vol.status == MediaOperationStatus.SUCCESS and vol.current_state and vol.current_state.volume_percent == 35

            muted = svc.media_mute()
            steps["mute"] = muted.to_dict()
            assert muted.status == MediaOperationStatus.SUCCESS and muted.current_state and muted.current_state.muted

            unmuted = svc.media_unmute()
            steps["unmute"] = unmuted.to_dict()
            assert unmuted.status == MediaOperationStatus.SUCCESS and unmuted.current_state and not unmuted.current_state.muted

            seek = svc.media_seek_to(position_seconds=2.5)
            steps["seek_to"] = seek.to_dict()
            assert seek.status == MediaOperationStatus.SUCCESS

            spd = svc.media_set_speed(rate=1.5)
            steps["set_speed"] = spd.to_dict()
            assert spd.status == MediaOperationStatus.SUCCESS and spd.current_state and spd.current_state.playback_rate == 1.5

            pause_res = svc.media_pause()
            steps["pause"] = pause_res.to_dict()
            assert pause_res.status == MediaOperationStatus.SUCCESS and pause_res.current_state and pause_res.current_state.paused
        finally:
            close_res = svc.close()
            steps["close"] = close_res.to_dict()
    return {"passed": True, "steps": steps}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run JARVIS Lite offline real-browser media smoke test.")
    parser.add_argument("--headed", action="store_true", help="Run visible browser window instead of headless.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON summary.")
    args = parser.parse_args(argv)
    out = run_media_smoke(headless=not args.headed)
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print("Media smoke test PASSED: play + progress + fullscreen + volume + mute + seek + speed + pause verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
