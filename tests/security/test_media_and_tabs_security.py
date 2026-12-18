"""Security, boundary, AI provenance, and policy regression tests for Part 3.4."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.discovery import BrowserBackendInfo
from jarvis_lite.tools.browser_control.playwright_backend import PlaywrightBrowserBackend
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import ExecutionContext
from jarvis_lite.tools.contracts import ActionResultStatus, ToolRequest, TrustedInputSource
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry
from tests.fakes_browser_media import FakeMultiTabMediaBackend


@pytest.mark.security
@pytest.mark.parametrize(
    ("section", "key", "bad_val"),
    [
        ("browser_media", "allow_global_keyboard_fallback", True),
        ("browser_media", "require_verified_focus_for_shortcuts", False),
        ("browser_tabs", "allow_unmanaged_tab_control", True),
        ("browser_tabs", "allow_close_last_tab", True),
        ("browser_tabs", "allow_force_close", True),
        ("browser_tabs", "require_close_confirmation", False),
    ],
)
def test_part3_4_security_config_invariants_enforced(section: str, key: str, bad_val: bool) -> None:
    cfg = copy.deepcopy(get_default_config_dict())
    cfg[section][key] = bad_val
    with pytest.raises(ConfigurationValidationError):
        validate_config_dict(cfg, raise_on_error=True)


@pytest.mark.security
def test_ai_caller_cannot_spoof_tab_close_confirmation_and_registry_has_no_arbitrary_js(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    assert len(reg.list_tools()) >= 103
    # Confirm zero arbitrary JS/shell/eval tools exist
    for t in reg.list_tools():
        assert "eval" not in t.tool_id
        assert "execute_js" not in t.tool_id
        assert "raw_script" not in t.tool_id

    mgr = ConfigurationManager(project_root=Path(__file__).resolve().parents[2])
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
    fake = FakeMultiTabMediaBackend()
    svc = BrowserToolService(project_root=tmp_path, config_manager=mgr, backend_factory=lambda: fake)
    svc.launch(headless=True)
    svc.new_tab(target="https://wikipedia.org")

    ex = ToolExecutor(reg)
    ai_ctx = ExecutionContext(
        session_id="sec_sess",
        input_source=TrustedInputSource.LOCAL_AI,
        config_snapshot=snap,
        services={"config_manager": mgr, "browser": svc},
    )
    # AI attempting to pass arguments={"confirmed": True} without confirmation_reference is blocked
    res = ex.execute(
        ToolRequest(
            tool_id="browser.tabs_close",
            arguments={"index": 2, "confirmed": True},
        ),
        ai_ctx,
    )
    assert res.status == ActionResultStatus.NEEDS_CONFIRMATION
    assert res.error_code == "TAB_CLOSE_REQUIRES_CONFIRMATION"
    assert svc.list_tabs().tab_count == 2
    svc.close()


@pytest.mark.security
def test_backend_rejects_unallowlisted_media_actions_and_selectors() -> None:
    bk = PlaywrightBrowserBackend()
    with pytest.raises(ValueError):
        bk.execute_media_action(action="alert('xss')")
    with pytest.raises(ValueError):
        bk.execute_media_action(action="play", prefer_selector="script#malicious")
