"""Integration & checkpoint tests for DOM search result selection, changed layout, and offline exit gate."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.discovery import BrowserBackendInfo
from jarvis_lite.tools.browser_control.dom.dom_service import filter_extracted_candidates
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import ToolRequest
from tests.fakes_browser_media import FakeMultiTabMediaBackend


@pytest.mark.unit
def test_dom_candidate_filtering_excludes_ads_hidden_channels_and_duplicates() -> None:
    raw = [
        {"title": "Home", "url": "https://www.youtube.com/", "is_visible": True, "is_sponsored": False, "kind": "nav_chrome", "selector_strategy": "primary"},
        {"title": "Ad Video", "url": "https://www.youtube.com/watch?v=ad1", "is_visible": True, "is_sponsored": True, "kind": "video", "selector_strategy": "primary"},
        {"title": "Hidden Video", "url": "https://www.youtube.com/watch?v=hid1", "is_visible": False, "is_sponsored": False, "kind": "video", "selector_strategy": "primary"},
        {"title": "First Real Video", "url": "https://www.youtube.com/watch?v=real1&pp=abc", "is_visible": True, "is_sponsored": False, "kind": "video", "selector_strategy": "primary"},
        {"title": "Duplicate Real Video", "url": "https://www.youtube.com/watch?v=real1", "is_visible": True, "is_sponsored": False, "kind": "video", "selector_strategy": "primary"},
        {"title": "Official Channel", "url": "https://www.youtube.com/@Channel", "is_visible": True, "is_sponsored": False, "kind": "channel", "selector_strategy": "primary"},
        {"title": "Second Real Video", "url": "https://www.youtube.com/watch?v=real2", "is_visible": True, "is_sponsored": False, "kind": "video", "selector_strategy": "primary"},
    ]
    elig, excl = filter_extracted_candidates(raw, video_only=True)
    assert [c.title for c in elig] == ["First Real Video", "Second Real Video"]
    assert elig[0].index == 1 and elig[1].index == 2
    assert len(excl) == 5


@pytest.mark.integration
def test_play_result_partial_execution_and_offline_local_commands_stay_healthy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    mgr = ConfigurationManager(project_root=repo_root)
    snap = mgr.load()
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

    class _DomFakeBackend(FakeMultiTabMediaBackend):
        def __init__(self) -> None:
            super().__init__()
            self.simulate_offline = False

        def inspect_page_landmarks(self, *, page_id=None):
            _ = page_id
            return {"is_search_results_page": True}

        def extract_search_dom_candidates(self, *, page_id=None):
            _ = page_id
            return {
                "page_url": self.tabs[self.active_page_id].url,
                "page_title": self.tabs[self.active_page_id].title,
                "layout_matched": True,
                "selector_strategy": "primary_youtube_or_fixture",
                "candidates": [
                    {
                        "title": "Sponsored Ad",
                        "url": "https://www.youtube.com/watch?v=ad99",
                        "is_visible": True,
                        "is_sponsored": True,
                        "kind": "video",
                        "selector_strategy": "primary",
                    },
                    {
                        "title": "Python First Video",
                        "url": "https://www.youtube.com/watch?v=vid_001",
                        "is_visible": True,
                        "is_sponsored": False,
                        "kind": "video",
                        "selector_strategy": "primary",
                    },
                ],
            }

        def navigate(self, *, url: str, timeout_ms: int, allow_local_network: bool, allow_test_fixture_loopback: bool, cancellation_token=None):
            if self.simulate_offline:
                from jarvis_lite.tools.browser_control.errors import BrowserNavigationError

                raise BrowserNavigationError("net::ERR_INTERNET_DISCONNECTED", error_code="INTERNET_UNAVAILABLE_LIKELY")
            res = super().navigate(
                url=url,
                timeout_ms=timeout_ms,
                allow_local_network=allow_local_network,
                allow_test_fixture_loopback=allow_test_fixture_loopback,
                cancellation_token=cancellation_token,
            )
            self.set_tab_elements(
                self.active_page_id,
                [
                    {
                        "index": 0,
                        "tag_name": "video",
                        "in_youtube_player": True,
                        "visible": True,
                        "has_box": True,
                        "width": 640,
                        "height": 360,
                        "paused": True,
                        "ended": False,
                        "ready_state": 4,
                        "current_time_seconds": 0.0,
                        "duration_seconds": 60.0,
                        "playback_rate": 1.0,
                        "volume_percent": 100,
                        "muted": False,
                        "fullscreen": False,
                        "has_source": True,
                    }
                ],
                url=url,
                title="Watch vid_001",
                is_youtube_watch=True,
            )
            return res

    fake = _DomFakeBackend()
    fake.freeze_progress = True  # Video opens & unpauses, but playback stalls!
    bsvc = BrowserToolService(project_root=tmp_path, config_manager=mgr, backend_factory=lambda: fake)
    bsvc.launch(headless=True)
    bsvc.navigate("https://www.youtube.com/results?search_query=python", auto_launch=False)

    # play_result opens destination cleanly & preserves destination_verified=True when playback stalls!
    app = JarvisApplication(project_root=repo_root, config_manager=mgr)
    app.initialize()
    try:
        ctx = create_trusted_context(
            session_id="exit_gate_sess",
            config_snapshot=snap,
            services={"config_manager": mgr, "browser": bsvc},
        )
        pr = app.tool_executor.execute(ToolRequest(tool_id="browser.play_result", arguments={"index": 1}), ctx)
        assert pr.error_code == "VIDEO_PAGE_OPENED_PLAYBACK_PENDING"
        assert pr.observed_state["destination_verified"] is True
        assert pr.observed_state["playback_verified"] is False
        assert "vid_001" in (pr.observed_state["destination_url"] or "")

        # Now simulate internet disconnection -> online search fails cleanly, local OS commands still work!
        fake.simulate_offline = True
        nav_fail = app.tool_executor.execute(
            ToolRequest(tool_id="browser.search_youtube", arguments={"query": "python"}),
            ctx,
        )
        assert nav_fail.status.value == "failed"

        mem_res = app.tool_executor.execute(ToolRequest(tool_id="system.resources"), ctx)
        assert mem_res.status.value == "ok"
        assert mem_res.observed_state["snapshot"]["process_rss_mb"] > 0
    finally:
        bsvc.close()
        app.shutdown()
