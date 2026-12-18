"""Security regression tests for Part 3.5 network diagnostics, reliability, and tool contracts."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.tools.browser import BrowserToolService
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
        ("network", "continuous_monitoring", True),
        ("network", "log_network_identifiers", True),
        ("browser_reliability", "max_mutation_retries", 1),
        ("browser_reliability", "automatic_browser_restart", True),
        ("browser_reliability", "automatic_page_restore", True),
        ("browser_reliability", "automatic_replay_after_timeout", True),
        ("browser_reliability", "automatic_retry_after_rate_limit", True),
        ("browser_reliability", "require_manual_consent", False),
        ("browser_reliability", "require_manual_authentication", False),
        ("browser_reliability", "require_manual_challenge_resolution", False),
        ("browser_reliability", "log_sensitive_failure_details", True),
    ],
)
def test_part3_5_security_config_invariants_enforced(section: str, key: str, bad_val) -> None:
    cfg = copy.deepcopy(get_default_config_dict())
    cfg[section][key] = bad_val
    with pytest.raises(ConfigurationValidationError):
        validate_config_dict(cfg, raise_on_error=True)


@pytest.mark.security
def test_ai_provenance_cannot_trigger_unauthorized_probe_or_browser_restart(tmp_path: Path) -> None:
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    assert len(reg.list_tools()) >= 103
    for t in reg.list_tools():
        assert "proxy" not in t.tool_id
        assert "scan" not in t.tool_id
        assert "captcha" not in t.tool_id

    mgr = ConfigurationManager(project_root=Path(__file__).resolve().parents[2])
    snap = mgr.load()
    # Simulate external probe policy enabled in config while AI lacks user confirmation
    from dataclasses import replace

    snap_probe_on = replace(
        snap,
        config=replace(snap.config, network=replace(snap.config.network, allow_external_probes=True)),
    )
    fake = FakeMultiTabMediaBackend()
    svc = BrowserToolService(project_root=tmp_path, config_manager=mgr, backend_factory=lambda: fake)
    ex = ToolExecutor(reg)
    ai_ctx = ExecutionContext(
        session_id="sec35",
        input_source=TrustedInputSource.LOCAL_AI,
        config_snapshot=snap_probe_on,
        services={"config_manager": mgr, "browser": svc},
    )

    # AI spoofing authorized=True rejected
    r_probe = ex.execute(ToolRequest(tool_id="network.diagnose", arguments={"provider": "google", "authorized": True}), ai_ctx)
    assert r_probe.status == ActionResultStatus.FAILED
    assert r_probe.error_code == "PERMISSION_DENIED"
    assert r_probe.observed_state["probe_executed"] is False

    # AI spoofing confirmed=True on session restart rejected
    r_rst = ex.execute(ToolRequest(tool_id="browser.recovery_restart_session", arguments={"confirmed": True}), ai_ctx)
    assert r_rst.status == ActionResultStatus.NEEDS_CONFIRMATION
    assert r_rst.error_code == "CONFIRMATION_REQUIRED"
    svc.close()


@pytest.mark.security
def test_dry_run_network_diagnose_and_restart_cause_zero_side_effects(tmp_path: Path) -> None:
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    mgr = ConfigurationManager(project_root=Path(__file__).resolve().parents[2])
    snap = mgr.load()
    svc = BrowserToolService(project_root=tmp_path, config_manager=mgr)
    ex = ToolExecutor(reg)
    ctx = ExecutionContext(
        session_id="dry35",
        input_source=TrustedInputSource.CLI_INTERACTIVE,
        config_snapshot=snap,
        services={"config_manager": mgr, "browser": svc},
    )
    r1 = ex.execute(ToolRequest(tool_id="network.diagnose", arguments={"provider": "google", "authorized": True}, dry_run=True), ctx)
    assert r1.status == ActionResultStatus.OK and r1.outcome.value == "DRY_RUN_COMPLETED"
    r2 = ex.execute(ToolRequest(tool_id="browser.recovery_restart_session", dry_run=True), ctx)
    assert r2.status == ActionResultStatus.OK and r2.outcome.value == "DRY_RUN_COMPLETED"
