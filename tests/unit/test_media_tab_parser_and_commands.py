"""Unit & command-pipeline tests for EN/HI/Hinglish browser media, tab, and history commands."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.commands.parser import parse_command
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.commands.service import CommandService
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.session.manager import SessionManager
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.discovery import BrowserBackendInfo
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry
from tests.fakes_browser_media import FakeMultiTabMediaBackend


@pytest.mark.unit
@pytest.mark.parametrize(
    ("text", "expected_phrase", "expected_args"),
    [
        ("play video", "play video", ()),
        ("video chalao", "play video", ()),
        ("वीडियो चलाओ", "play video", ()),
        ("pause video", "pause video", ()),
        ("video roko", "pause video", ()),
        ("वीडियो रोको", "pause video", ()),
        ("resume video", "resume video", ()),
        ("video status", "video status", ()),
        ("enter fullscreen", "enter fullscreen", ()),
        ("exit fullscreen", "exit fullscreen", ()),
        ("set video volume 45", "set video volume", ("45",)),
        ("mute video", "mute video", ()),
        ("unmute video", "unmute video", ()),
        ("forward video 10 seconds", "seek video", ("10",)),
        ("rewind video 10 seconds", "seek video", ("-10",)),
        ("video 15 second peeche karo", "seek video", ("-15",)),
        ("seek video to 40", "seek video to", ("40",)),
        ("playback speed 1.5", "set video speed", ("1.5",)),
        ("list tabs", "list tabs", ()),
        ("khule tabs dikhao", "list tabs", ()),
        ("new tab", "new tab", ()),
        ("open wikipedia.org in new tab", "new tab", ("wikipedia.org",)),
        ("next tab", "next tab", ()),
        ("agla tab", "next tab", ()),
        ("previous tab", "previous tab", ()),
        ("select tab 2", "select tab", ("2",)),
        ("close tab 2", "close tab", ("2",)),
        ("confirm tab close 2", "confirm tab close", ("2",)),
        ("browser back", "browser back", ()),
        ("browser mein peeche jao", "browser back", ()),
        ("browser forward", "browser forward", ()),
        ("reload page", "reload page", ()),
    ],
)
def test_multilingual_media_tab_history_parsing(
    text: str, expected_phrase: str, expected_args: tuple[str, ...]
) -> None:
    reg = CommandRegistry()
    register_builtin_commands(reg)
    parsed = parse_command(text, text, reg.all_matchable_phrases())
    assert parsed.matched_phrase == expected_phrase
    assert parsed.positional_args == expected_args
    assert not parsed.is_negated
    assert not parsed.is_compound


@pytest.mark.unit
def test_disambiguation_against_os_audio_media_and_part3_3_future_stubs() -> None:
    reg = CommandRegistry()
    register_builtin_commands(reg)
    phrases = reg.all_matchable_phrases()

    # Phase 02 OS audio & OS media remain cleanly distinct
    assert parse_command("set volume 40", "set volume 40", phrases).matched_phrase == "set volume"
    assert parse_command("pause music", "pause music", phrases).matched_phrase == "pause media"

    # Part 3.3 search result DOM selection remains gated in future stub
    assert parse_command("play the first youtube video", "play the first youtube video", phrases).matched_phrase == "future browser interaction"

    # Negations & compound requests rejected cleanly
    assert parse_command("video pause mat karo", "video pause mat karo", phrases).is_negated is True
    assert parse_command("don't close tab", "don't close tab", phrases).is_negated is True
    assert parse_command("tab band mat karo", "tab band mat karo", phrases).is_negated is True
    assert parse_command("pause video and shutdown", "pause video and shutdown", phrases).is_compound is True


@pytest.mark.integration
def test_command_pipeline_executes_media_tab_and_history_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    browser_svc = BrowserToolService(
        project_root=tmp_path,
        config_manager=mgr,
        backend_factory=lambda: fake,
    )
    browser_svc.launch(headless=True)
    fake.set_tab_elements(
        "P1",
        [
            {
                "index": 0,
                "tag_name": "video",
                "in_youtube_player": False,
                "in_ad_container": False,
                "visible": True,
                "has_box": True,
                "width": 480,
                "height": 270,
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
                "has_source": True,
            }
        ],
        url="https://example.org/watch",
        title="Video Tab",
    )

    cmd_reg = CommandRegistry()
    register_builtin_commands(cmd_reg)
    tool_reg = ToolRegistry()
    register_builtin_tools(tool_reg, finalize=True)
    tool_exec = ToolExecutor(tool_reg)
    sess = SessionManager(language="english")
    cmd_svc = CommandService(
        registry=cmd_reg,
        config_manager=mgr,
        session_manager=sess,
        logger=logging.getLogger("jarvis_lite.test"),
        initial_services={
            "config_manager": mgr,
            "tool_registry": tool_reg,
            "tool_executor": tool_exec,
            "browser": browser_svc,
        },
    )

    assert cmd_svc.process_text("video chalao").status == CommandResultStatus.SUCCESS
    assert cmd_svc.process_text("enter fullscreen").status == CommandResultStatus.SUCCESS
    assert cmd_svc.process_text("set video volume 30").status == CommandResultStatus.SUCCESS
    assert cmd_svc.process_text("video roko").status == CommandResultStatus.SUCCESS

    assert cmd_svc.process_text("open wikipedia.org in new tab").status == CommandResultStatus.SUCCESS
    tabs_res = cmd_svc.process_text("khule tabs dikhao")
    assert tabs_res.status == CommandResultStatus.SUCCESS

    # Unconfirmed close fails with TAB_CLOSE_REQUIRES_CONFIRMATION; confirm succeeds
    need_conf = cmd_svc.process_text("close tab 2")
    assert need_conf.status == CommandResultStatus.REQUIRES_CONFIRMATION
    assert need_conf.error_code == "TAB_CLOSE_REQUIRES_CONFIRMATION"

    conf = cmd_svc.process_text("confirm tab close 2")
    assert conf.status == CommandResultStatus.SUCCESS

    browser_svc.close()
