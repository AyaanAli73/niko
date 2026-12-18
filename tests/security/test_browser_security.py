"""Security invariant and URL/profile boundary tests for browser automation (Part 3.1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.models import BrowserNavigationStatus


@pytest.mark.security
@pytest.mark.parametrize(
    ("key", "bad_value"),
    [
        ("use_dedicated_profile", False),
        ("allow_personal_profile", True),
        ("allow_remote_debugging", True),
        ("allow_arbitrary_launch_args", True),
        ("allow_downloads", True),
        ("ignore_https_errors", True),
        ("allow_file_urls", True),
        ("allow_javascript_urls", True),
    ],
)
def test_browser_security_config_invariants_rejected(key: str, bad_value: bool) -> None:
    data = get_default_config_dict()
    data["browser"][key] = bad_value
    with pytest.raises(ConfigurationValidationError):
        validate_config_dict(data, raise_on_error=True)


@pytest.mark.security
@pytest.mark.parametrize(
    "bad_dir",
    [
        "../outside",
        "C:/Users/Public/Chrome/User Data",
        "AppData\\Local\\Google\\Chrome\\User Data",
    ],
)
def test_browser_unsafe_profile_directory_rejected(bad_dir: str) -> None:
    data = get_default_config_dict()
    data["browser"]["profile_directory"] = bad_dir
    with pytest.raises(ConfigurationValidationError):
        validate_config_dict(data, raise_on_error=True)


@pytest.mark.security
@pytest.mark.parametrize(
    "unsafe_target",
    [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///C:/Windows/win.ini",
        "chrome://settings",
        "edge://settings",
        "ms-settings:windowsupdate",
        "http://127.0.0.1:8080/",
        "http://localhost:3000/",
        "http://169.254.169.254/latest/meta-data/",
        "https://admin:password@example.com/",
    ],
)
def test_browser_service_blocks_unsafe_targets_before_launch(tmp_path: Path, unsafe_target: str) -> None:
    mgr = ConfigurationManager(project_root=tmp_path)
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
        }
    )
    launched = []
    svc = BrowserToolService(
        project_root=tmp_path,
        config_manager=mgr,
        backend_factory=lambda: launched.append("called"),  # type: ignore[arg-type, return-value]
    )
    res = svc.navigate(unsafe_target)
    assert res.status == BrowserNavigationStatus.BLOCKED
    assert launched == []
