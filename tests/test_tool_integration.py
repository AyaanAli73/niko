"""End-to-end Phase 02 integration & registry-derived contract tests (Sections 70–71)."""

from __future__ import annotations

from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.application_registry.models import (
    ApplicationLaunchResult,
    ApplicationLaunchStatus,
)
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResultStatus,
    ToolRequest,
    TrustedInputSource,
)
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlResult,
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.window_management.models import (
    WindowActionResult,
    WindowActionStatus,
    WindowOperation,
)


def test_registry_derived_contract_validation_and_dry_run_safety() -> None:
    app = JarvisApplication()
    app.initialize()
    try:
        reg = app.tool_registry
        ex = app.tool_executor
        assert reg.is_finalized
        assert len(reg.list_tools()) >= 35

        ctx = create_trusted_context(
            session_id="int-contract",
            input_source=TrustedInputSource.CLI_ONESHOT,
            config_snapshot=app.snapshot,
            services={"config_manager": app._config_manager},
        )
        # Every registered tool rejects unknown extra arguments cleanly
        for defn in reg.list_tools():
            res = ex.execute(
                ToolRequest(tool_id=defn.tool_id, arguments={"__unexpected_field__": 123}, dry_run=True),
                ctx,
            )
            assert res.status == ActionResultStatus.FAILED
            assert res.error_code == "UNKNOWN_ARGUMENT"
    finally:
        app.shutdown()


def test_command_to_tool_executor_end_to_end_flows() -> None:
    app = JarvisApplication()
    app.initialize()
    try:
        # Integration A: chrome kholo -> apps.open -> ToolExecutor -> ApplicationToolService.open
        fake_app = ApplicationLaunchResult(
            request_id="r1",
            app_id="google_chrome",
            display_name="Google Chrome",
            status=ApplicationLaunchStatus.LAUNCHED_VERIFIED,
            message="Chrome launched.",
        )
        with patch("jarvis_lite.tools.apps.ApplicationToolService.open", return_value=fake_app) as mock_open:
            r_cmd = app.command_service.process_text("chrome kholo")
        mock_open.assert_called_once()
        assert r_cmd.status == CommandResultStatus.SUCCESS
        assert r_cmd.data["outcome"] == "VERIFIED"

        # Integration B: volume 40 kar do -> audio.set_volume -> ToolExecutor -> read-back evidence
        fake_audio = SystemControlResult(
            request_id="r2",
            operation=SystemControlOperation.AUDIO_SET_VOLUME,
            target_reference="Mock Headphones",
            status=SystemControlStatus.SUCCESS_VERIFIED,
            verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
            requested_value=40,
            observed_value_before=50,
            observed_value_after=40,
            safe_message="Volume set to 40%.",
        )
        with patch("jarvis_lite.tools.system_control.audio_controller.AudioController.execute", return_value=fake_audio):
            r_vol = app.command_service.process_text("volume 40 kar do")
        assert r_vol.status == CommandResultStatus.SUCCESS
        assert r_vol.data["verification"]["verified"] is True

        # Integration C & F: Direct ToolExecutor windows.focus & windows.close confirmation check
        ctx = create_trusted_context(
            session_id="int-win",
            input_source=TrustedInputSource.CLI_INTERACTIVE,
            config_snapshot=app.snapshot,
            services={"config_manager": app._config_manager},
        )
        fake_focus = WindowActionResult(
            request_id="r3",
            operation=WindowOperation.FOCUS,
            app_id="notepad",
            target_reference="W1",
            status=WindowActionStatus.SUCCESS_VERIFIED,
            message="Focused Notepad.",
        )
        with patch("jarvis_lite.tools.windows.WindowToolService.focus", return_value=fake_focus):
            r_foc = app.tool_executor.execute(ToolRequest(tool_id="windows.focus", arguments={"window_id": "W1"}), ctx)
        assert r_foc.status == ActionResultStatus.OK
        assert r_foc.outcome == ActionOutcome.VERIFIED

        fake_close_conf = WindowActionResult(
            request_id="r4",
            operation=WindowOperation.CLOSE,
            app_id="notepad",
            target_reference="W1",
            status=WindowActionStatus.REQUIRES_CONFIRMATION,
            confirmation_id="c-123",
            message="Confirm close?",
        )
        with patch("jarvis_lite.tools.windows.WindowToolService.close", return_value=fake_close_conf):
            r_cls = app.tool_executor.execute(ToolRequest(tool_id="windows.close", arguments={"window_id": "W1"}), ctx)
        assert r_cls.status == ActionResultStatus.NEEDS_CONFIRMATION
        assert r_cls.confirmation_reference == "c-123"
    finally:
        app.shutdown()
