"""Unit and security tests for URL, website alias, scheme, and SSRF validation."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.browser_control.url_validator import (
    validate_navigation_target,
    validate_redirect_url,
)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected_url", "expected_kind"),
    [
        ("https://example.com", "https://example.com/", "url"),
        ("http://example.com/docs?q=1", "http://example.com/docs?q=1", "url"),
        ("youtube", "https://www.youtube.com/", "website_alias"),
        ("Google Website", "https://www.google.com/", "website_alias"),
        ("github", "https://github.com/", "website_alias"),
        ("wikipedia", "https://www.wikipedia.org/", "website_alias"),
        ("gmail", "https://mail.google.com/", "website_alias"),
        ("stackoverflow", "https://stackoverflow.com/", "website_alias"),
        ("docs.python.org/3/", "https://docs.python.org/3/", "domain"),
        ("Example.COM", "https://example.com/", "domain"),
    ],
)
def test_valid_urls_aliases_and_bare_domains(raw: str, expected_url: str, expected_kind: str) -> None:
    res = validate_navigation_target(raw)
    assert res.valid is True
    assert res.normalized_url == expected_url
    assert res.resolution_kind == expected_kind


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    ("raw", "expected_code"),
    [
        ("", "BROWSER_INVALID_URL"),
        ("   ", "BROWSER_INVALID_URL"),
        ("open latest python videos", "BROWSER_INVALID_URL"),
        ("javascript:alert(1)", "BROWSER_BLOCKED_SCHEME"),
        ("JaVaScRiPt:alert(1)", "BROWSER_BLOCKED_SCHEME"),
        ("data:text/html,<script>alert(1)</script>", "BROWSER_BLOCKED_SCHEME"),
        ("file:///C:/Windows/win.ini", "BROWSER_BLOCKED_SCHEME"),
        ("vbscript:msgbox(1)", "BROWSER_BLOCKED_SCHEME"),
        ("chrome://settings", "BROWSER_BLOCKED_SCHEME"),
        ("edge://settings", "BROWSER_BLOCKED_SCHEME"),
        ("devtools://devtools/bundled/inspector.html", "BROWSER_BLOCKED_SCHEME"),
        ("ms-settings:windowsupdate", "BROWSER_BLOCKED_SCHEME"),
        ("https://user:secret@example.com/", "BROWSER_BLOCKED_TARGET"),
        ("http://localhost:8080/", "BROWSER_BLOCKED_TARGET"),
        ("http://127.0.0.1:8080/", "BROWSER_BLOCKED_TARGET"),
        ("http://192.168.1.1/", "BROWSER_BLOCKED_TARGET"),
        ("http://10.0.0.1/", "BROWSER_BLOCKED_TARGET"),
        ("http://169.254.169.254/latest/meta-data/", "BROWSER_BLOCKED_TARGET"),
        ("https://example.com\nrm -rf", "BROWSER_INVALID_URL"),
        ("https://example.com/`id`", "BROWSER_INVALID_URL"),
        ("https://example.com/" + ("a" * 2100), "BROWSER_INVALID_URL"),
    ],
)
def test_dangerous_and_malformed_urls_blocked(raw: str, expected_code: str) -> None:
    res = validate_navigation_target(raw)
    assert res.valid is False
    assert res.normalized_url is None
    assert res.error_code == expected_code


@pytest.mark.unit
def test_loopback_fixture_narrow_opt_in_and_redirect_blocking() -> None:
    # Fixture loopback only allows 127.0.0.1, NOT 169.254.169.254 or 192.168.1.1
    ok = validate_navigation_target("http://127.0.0.1:12345/index.html", allow_test_fixture_loopback=True)
    assert ok.valid is True
    assert ok.is_local is True

    still_blocked = validate_navigation_target("http://192.168.1.1/", allow_test_fixture_loopback=True)
    assert still_blocked.valid is False

    meta_blocked = validate_redirect_url("http://169.254.169.254/latest/", allow_local_network=True, allow_test_fixture_loopback=True)
    assert meta_blocked.valid is False
    assert meta_blocked.error_code == "BROWSER_REDIRECT_BLOCKED"

    file_redir = validate_redirect_url("file:///C:/Windows/System32/drivers/etc/hosts", allow_test_fixture_loopback=True)
    assert file_redir.valid is False
    assert file_redir.error_code == "BROWSER_REDIRECT_BLOCKED"
