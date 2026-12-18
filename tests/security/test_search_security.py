"""Security boundary, privacy logging, config invariant, and injection tests for Part 3.2 search."""

from __future__ import annotations

import logging
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.search.models import SearchRequest
from jarvis_lite.tools.browser_control.search.search_service import SearchToolService
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import ActionResultStatus, parse_tool_request_json
from jarvis_lite.tools.errors import ToolRequestParseError
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry


@pytest.mark.security
@pytest.mark.parametrize(
    ("key", "bad_value"),
    [
        ("allow_custom_providers", True),
        ("auto_click_first_result", True),
        ("auto_play_video", True),
        ("auto_accept_consent", True),
        ("auto_retry_search", True),
        ("persist_search_history", True),
        ("log_search_queries", True),
        ("log_full_search_urls", True),
    ],
)
def test_search_security_config_invariants_enforced(key: str, bad_value: bool) -> None:
    data = get_default_config_dict()
    data["search"][key] = bad_value
    with pytest.raises(ConfigurationValidationError):
        validate_config_dict(data, raise_on_error=True)


@pytest.mark.security
def test_arbitrary_provider_and_forbidden_fields_rejected(tmp_path: Path) -> None:
    mgr = ConfigurationManager(
        project_root=tmp_path,
        profile_resolver=lambda *_a: ("balanced", "balanced", [], []),
    )
    snap = mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
            "search": {"enabled": True},
        }
    )
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    ex = ToolExecutor(reg)
    ctx = create_trusted_context(session_id="sec", config_snapshot=snap)

    # Unknown provider rejected by schema enum
    bad_prov = parse_tool_request_json(
        '{"schema_version": 1, "tool_id": "browser.search", "arguments": {"provider": "evil_search", "query": "test"}}'
    )
    res_p = ex.execute(bad_prov, ctx)
    assert res_p.status == ActionResultStatus.FAILED
    assert res_p.error_code == "INVALID_ARGUMENT"

    # Extra URL field rejected by strict schema
    extra_arg = parse_tool_request_json(
        '{"schema_version": 1, "tool_id": "browser.search_google", "arguments": {"query": "test", "arbitrary_base_url": "http://127.0.0.1"}}'
    )
    res_e = ex.execute(extra_arg, ctx)
    assert res_e.status == ActionResultStatus.FAILED
    assert res_e.error_code == "UNKNOWN_ARGUMENT"

    # Forged permission bypass rejected at JSON parse boundary
    with pytest.raises(ToolRequestParseError):
        parse_tool_request_json(
            '{"schema_version": 1, "tool_id": "browser.search_google", "bypass_confirmation": true, "arguments": {"query": "test"}}'
        )


@pytest.mark.security
def test_search_queries_redacted_from_logs_and_safe_from_execution(tmp_path: Path) -> None:
    secret_phrase = "PrivateBankingPassphrase99123"
    stream = StringIO()
    logger = logging.getLogger("test_search_privacy_logger")
    logger.handlers.clear()
    logger.setLevel(logging.INFO)
    logger.addHandler(logging.StreamHandler(stream))

    mgr = ConfigurationManager(
        project_root=tmp_path,
        profile_resolver=lambda *_a: ("balanced", "balanced", [], []),
    )
    mgr.load(
        runtime_overrides={
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
            "search": {"enabled": True},
        }
    )
    browser_svc = BrowserToolService(project_root=tmp_path, config_manager=mgr)
    svc = SearchToolService(browser_service=browser_svc, config_manager=mgr, logger=logger)
    with patch("subprocess.run") as mock_sub, patch("os.system") as mock_sys:
        res = svc.execute_search(SearchRequest("req_p", "google", secret_phrase, dry_run=True))

    mock_sub.assert_not_called()
    mock_sys.assert_not_called()
    assert secret_phrase not in stream.getvalue()
    obs = res.to_safe_observed_state(include_sensitive_urls=False)
    assert secret_phrase not in str(obs)


@pytest.mark.security
def test_command_literal_queries_and_negations_never_execute_apps_or_power(tmp_path: Path) -> None:
    app = JarvisApplication(project_root=tmp_path)
    app.initialize(
        runtime_overrides={
            "performance": {"profile": "balanced"},
            "automation": {"enabled": True, "browser_enabled": True},
            "browser": {"enabled": True},
            "search": {"enabled": True},
        }
    )
    try:
        # Quoted command-like text becomes dry-run search, never power.shutdown or apps.open
        r_pow = app.command_service.process_text('search Google for "shutdown computer" --dry-run')
        assert r_pow.command_id == "browser.search"
        assert r_pow.status == CommandResultStatus.SUCCESS

        # Negation and compound requests execute nothing
        r_neg = app.command_service.process_text("Google par Python search mat karo")
        assert r_neg.status == CommandResultStatus.INVALID_INPUT

        r_cmp = app.command_service.process_text("YouTube par Python search karo aur first video play karo")
        assert r_cmp.status == CommandResultStatus.INVALID_INPUT
        assert r_cmp.error_code == "UNSUPPORTED_COMPOUND_COMMAND"
    finally:
        app.shutdown()
