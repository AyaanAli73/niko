"""Security regression tests for Part 2.3 input automation boundaries."""

from __future__ import annotations

import logging
from io import StringIO
from unittest.mock import patch

import pytest

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.application import JarvisApplication


@pytest.mark.security
@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("allow_protected_targets", True),
        ("allow_arbitrary_shortcuts", True),
        ("allow_terminal_typing", True),
    ],
)
def test_unsafe_input_config_flags_rejected(key: str, value: bool) -> None:
    data = get_default_config_dict()
    data["input_control"][key] = value
    with pytest.raises(ConfigurationValidationError) as exc:
        validate_config_dict(data)
    assert any(issue.code == "SECURITY_POLICY_VIOLATION" for issue in exc.value.issues)


@pytest.mark.security
def test_negated_and_compound_input_commands_blocked_before_sendinput() -> None:
    app = JarvisApplication()
    app.initialize()
    try:
        with patch("jarvis_lite.tools.windows_native.input_api.win32_input_api.send_vk_events") as mock_vk, patch(
            "jarvis_lite.tools.windows_native.input_api.win32_input_api.send_unicode_units"
        ) as mock_uni, patch(
            "jarvis_lite.tools.windows_native.input_api.win32_input_api.send_mouse_button"
        ) as mock_mb:
            for cmd in (
                "Do not click at 500 300",
                "Don't type anything into notepad",
                "Notepad mein mat likho",
                'type "Hello" into notepad and close notepad',
                "press ctrl+c in notepad and then click at 400 400",
            ):
                res = app.command_service.process_text(cmd)
                assert res.status == CommandResultStatus.INVALID_INPUT
            mock_vk.assert_not_called()
            mock_uni.assert_not_called()
            mock_mb.assert_not_called()
    finally:
        app.shutdown()


@pytest.mark.security
def test_typed_text_never_leaks_into_result_data_or_logs() -> None:
    app = JarvisApplication()
    app.initialize()
    secret = "SuperSecretPassphrase991!"
    log_stream = StringIO()
    handler = logging.StreamHandler(log_stream)
    logging.getLogger("jarvis_lite").addHandler(handler)
    try:
        with patch("jarvis_lite.tools.input_control.target_guard.InputTargetGuard.validate_named_target") as mock_guard, patch(
            "jarvis_lite.tools.input_control.target_guard.InputTargetGuard.verify_still_foreground",
            return_value=None,
        ), patch(
            "jarvis_lite.tools.windows_native.input_api.win32_input_api.send_unicode_units"
        ) as mock_uni:
            from jarvis_lite.tools.window_management.models import (
                WindowBounds,
                WindowInfo,
                WindowState,
            )
            from jarvis_lite.tools.windows_native.input_api import SendInputOutcome

            mock_guard.return_value = WindowInfo(
                window_id="W1",
                native_handle=900,
                process_id=1234,
                process_creation_time=10.0,
                app_id="notepad",
                app_display_name="Notepad",
                title="Notepad",
                window_class="Notepad",
                state=WindowState.NORMAL,
                visible=True,
                foreground=True,
                minimized=False,
                maximized=False,
                cloaked=False,
                bounds=WindowBounds(0, 0, 800, 600),
            )
            mock_uni.return_value = SendInputOutcome(len(secret) * 2, len(secret) * 2, True)

            res = app.command_service.process_text(f'type "{secret}" into notepad')
        mock_uni.assert_called()
        assert res.status == CommandResultStatus.SUCCESS
        assert secret not in res.message
        assert secret not in str(res.data)
        assert secret not in log_stream.getvalue()
    finally:
        logging.getLogger("jarvis_lite").removeHandler(handler)
        app.shutdown()


@pytest.mark.security
def test_prohibited_shortcut_blocked_by_command_pipeline() -> None:
    app = JarvisApplication()
    app.initialize()
    try:
        with patch("jarvis_lite.tools.input_control.target_guard.InputTargetGuard.validate_named_target") as mock_guard:
            from jarvis_lite.tools.window_management.models import (
                WindowBounds,
                WindowInfo,
                WindowState,
            )

            mock_guard.return_value = WindowInfo(
                window_id="W1",
                native_handle=900,
                process_id=1234,
                process_creation_time=10.0,
                app_id="notepad",
                app_display_name="Notepad",
                title="Notepad",
                window_class="Notepad",
                state=WindowState.NORMAL,
                visible=True,
                foreground=True,
                minimized=False,
                maximized=False,
                cloaked=False,
                bounds=WindowBounds(0, 0, 800, 600),
            )
            res = app.command_service.process_text("press alt+f4 in notepad")
        assert res.status == CommandResultStatus.INVALID_INPUT
        assert res.error_code == "PROHIBITED_SHORTCUT"
    finally:
        app.shutdown()
