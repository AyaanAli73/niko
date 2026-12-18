"""Security regression tests for unified tool calling boundaries (Section 68)."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import (
    ActionResultStatus,
    ToolRequest,
    TrustedInputSource,
)
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry


@pytest.mark.security
@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("tools", "reject_unknown_tools", False),
        ("tools", "max_mutation_retries", 2),
        ("permissions", "allow_arbitrary_shell", True),
        ("permissions", "allow_arbitrary_python", True),
        ("permissions", "allow_elevated_execution", True),
        ("permissions", "deny_unknown_permissions", False),
        ("permissions", "require_confirmation_for_disruptive_actions", False),
    ],
)
def test_unsafe_tool_and_permission_config_rejected(section: str, key: str, value) -> None:
    data = get_default_config_dict()
    data[section][key] = value
    with pytest.raises(ConfigurationValidationError):
        validate_config_dict(data)


@pytest.mark.security
def test_unknown_disabled_power_and_shell_requests_never_hit_backends() -> None:
    snap = ConfigurationManager().load()
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    executor = ToolExecutor(reg)
    ctx = create_trusted_context(
        session_id="sec-s1",
        input_source=TrustedInputSource.LOCAL_AI,
        config_snapshot=snap,
    )

    with patch("subprocess.run") as mock_sub, patch("subprocess.Popen") as mock_popen, patch(
        "jarvis_lite.tools.windows_native.power_api.WindowsPowerBackend.execute_power_transition"
    ) as mock_pwr:
        for tid in ("shell.exec", "python.eval", "power.shutdown", "power.restart", "media.play", "display.set_brightness"):
            res = executor.execute(ToolRequest(tool_id=tid, arguments={}), ctx)
            assert res.status == ActionResultStatus.FAILED
            assert res.error_code in {"TOOL_NOT_FOUND", "FEATURE_DISABLED", "PERMISSION_DENIED", "CONFIRMATION_REQUIRED", "MISSING_ARGUMENT"}

        mock_sub.assert_not_called()
        mock_popen.assert_not_called()
        mock_pwr.assert_not_called()
