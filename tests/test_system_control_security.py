"""Security boundary tests for Part 2.4 system controls, config, negations, and power."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.application import JarvisApplication


@pytest.mark.security
@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("power", "allow_force_actions", True),
        ("power", "require_confirmation", False),
        ("audio", "min_volume_percent", 110),
        ("display", "min_brightness_percent", 0),
    ],
)
def test_unsafe_system_control_config_rejected(section: str, key: str, value) -> None:
    data = get_default_config_dict()
    data[section][key] = value
    with pytest.raises(ConfigurationValidationError):
        validate_config_dict(data)


@pytest.mark.security
def test_negated_and_compound_system_commands_blocked_before_backends() -> None:
    app = JarvisApplication()
    app.initialize()
    try:
        with patch("jarvis_lite.tools.windows_native.audio_backend.PycawAudioBackend.write_volume_scalar") as mock_vol, patch(
            "jarvis_lite.tools.windows_native.audio_backend.PycawAudioBackend.write_mute"
        ) as mock_mute, patch(
            "jarvis_lite.tools.windows_native.power_api.WindowsPowerBackend.execute_power_transition"
        ) as mock_pwr:
            for cmd in (
                "Don't mute",
                "Do not increase volume",
                "Volume mat badhao",
                "Computer band mat karo",
                "आवाज़ बंद मत करो",
                "volume 40 and then shutdown computer",
                "mute and play music",
            ):
                res = app.command_service.process_text(cmd)
                assert res.status == CommandResultStatus.INVALID_INPUT, f"Command should be blocked: {cmd}"

            mock_vol.assert_not_called()
            mock_mute.assert_not_called()
            mock_pwr.assert_not_called()
    finally:
        app.shutdown()


@pytest.mark.security
def test_shutdown_command_never_executes_when_disabled_or_forced() -> None:
    app = JarvisApplication()
    app.initialize()
    try:
        with patch(
            "jarvis_lite.tools.windows_native.power_api.WindowsPowerBackend.execute_power_transition"
        ) as mock_pwr, patch("subprocess.run") as mock_sub:
            for cmd in ("shutdown computer", "computer band karo", "shutdown computer --force", "restart computer"):
                res = app.command_service.process_text(cmd)
                assert res.status in {CommandResultStatus.NOT_AVAILABLE, CommandResultStatus.FAILED}
            mock_pwr.assert_not_called()
            mock_sub.assert_not_called()
    finally:
        app.shutdown()
