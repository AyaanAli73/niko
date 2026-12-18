"""Security boundary, configuration safety, privacy, and offline denial tests."""

from __future__ import annotations

import socket
from unittest.mock import patch

import pytest

from niko.commands.models import CommandResultStatus
from niko.config.defaults import get_default_config_dict
from niko.config.errors import ConfigurationValidationError
from niko.config.validator import validate_config_dict
from niko.core.application import NikoApplication


@pytest.mark.security
@pytest.mark.parametrize(
    "payload",
    [
        "__import__('os').system('calc')",
        "powershell -Command Get-Process",
        "cmd /c dir",
        "eval('1+1')",
        "exec('import os')",
        "Do not exit",
        "Don't clear the terminal",
        "Show RAM and then exit",
        "create a folder",
        "Search YouTube",
        "Search Google",
        "play a video",
        "Speak naturally",
    ],
)
def test_command_execution_boundaries(jarvis_app: NikoApplication, payload: str) -> None:
    """Verify untrusted, negated, compound, and future inputs never execute subprocesses."""
    with patch("subprocess.run") as mock_sub, patch("os.system") as mock_sys:
        res = jarvis_app.command_service.process_text(payload)
    assert res.status in {
        CommandResultStatus.UNKNOWN_COMMAND,
        CommandResultStatus.INVALID_INPUT,
        CommandResultStatus.NOT_IMPLEMENTED,
    }
    mock_sub.assert_not_called()
    mock_sys.assert_not_called()


@pytest.mark.security
@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("ai", "allow_cloud_fallback", True),
        ("automation", "allow_arbitrary_shell", True),
        ("security", "allow_arbitrary_command_execution", True),
    ],
)
def test_configuration_security_flags_rejected(section: str, key: str, value: bool) -> None:
    data = get_default_config_dict()
    data[section][key] = value
    with pytest.raises(ConfigurationValidationError):
        validate_config_dict(data)


@pytest.mark.security
def test_offline_network_denial(jarvis_app: NikoApplication) -> None:
    """Verify core foundation commands operate with Python outbound sockets blocked."""

    def _deny_network(*_args, **_kwargs):
        raise OSError("Network access blocked by offline test policy.")

    with patch.object(socket, "create_connection", side_effect=_deny_network):
        for cmd in ("status", "ram", "cpu", "storage", "profile", "help"):
            res = jarvis_app.command_service.process_text(cmd)
            assert res.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}
