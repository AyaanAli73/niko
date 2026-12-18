"""Unit tests for ApplicationLauncher (dry-run, disabled, cancellation, budgets, errors)."""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.core.resource_budget import ResourceBudgetManager, ResourceSnapshot
from jarvis_lite.tools.application_registry.discovery import ApplicationDiscoverer
from jarvis_lite.tools.application_registry.errors import ApplicationLaunchError
from jarvis_lite.tools.application_registry.launcher import ApplicationLauncher
from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
    ApplicationLaunchRequest,
    ApplicationLaunchStatus,
    ProcessRecord,
    WindowObservation,
)
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
from jarvis_lite.tools.application_registry.verification import LaunchVerifier


def _setup_launcher(exe_path: Path, launch_fn=None, verifier=None):
    reg = ApplicationRegistry(
        discoverer=ApplicationDiscoverer(registry_reader=lambda _: str(exe_path)),
        load_builtin=False,
    )
    reg.register(
        ApplicationDefinition(
            app_id="notepad",
            display_name="Notepad",
            category=ApplicationCategory.PRODUCTIVITY,
            aliases=("notepad",),
            expected_executable_names=("notepad.exe",),
            expected_process_names=("notepad.exe",),
            app_paths_keys=("notepad.exe",),
        )
    )
    resolver = ApplicationResolver(reg)
    return ApplicationLauncher(
        resolver=resolver,
        verifier=verifier or LaunchVerifier(process_finder=lambda *a, **k: [], window_finder=lambda _: []),
        launch_fn=launch_fn or (lambda **_kw: 4242),
    )


class TestApplicationLauncher(unittest.TestCase):
    def test_dry_run_and_disabled_do_not_launch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "notepad.exe"
            exe.write_bytes(b"MZ")
            mock_launch = MagicMock(return_value=111)
            launcher = _setup_launcher(exe, launch_fn=mock_launch)

            with patch("jarvis_lite.tools.application_registry.launcher.platform.system", return_value="Windows"), patch(
                "jarvis_lite.tools.application_registry.discovery.platform.system", return_value="Windows"
            ):
                dry = launcher.open_application(ApplicationLaunchRequest("notepad", dry_run=True))
                self.assertEqual(dry.status, ApplicationLaunchStatus.DRY_RUN_VALID)
                mock_launch.assert_not_called()

                disabled = launcher.open_application(
                    ApplicationLaunchRequest("notepad"), automation_enabled=False
                )
                self.assertEqual(disabled.status, ApplicationLaunchStatus.DISABLED)
                mock_launch.assert_not_called()

    def test_cancellation_before_launch_prevents_spawn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "notepad.exe"
            exe.write_bytes(b"MZ")
            mock_launch = MagicMock(return_value=111)
            launcher = _setup_launcher(exe, launch_fn=mock_launch)
            token = threading.Event()
            token.set()

            res = launcher.open_application(ApplicationLaunchRequest("notepad", cancellation_token=token))
            self.assertEqual(res.status, ApplicationLaunchStatus.CANCELLED)
            mock_launch.assert_not_called()

    def test_existing_instance_and_launch_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "notepad.exe"
            exe.write_bytes(b"MZ")
            verifier = MagicMock()
            verifier.observe_existing.return_value = (
                [ProcessRecord(pid=99, name="notepad.exe", exe_path=str(exe))],
                [WindowObservation(hwnd=555, pid=99, is_visible=True)],
            )
            mock_launch = MagicMock(return_value=111)
            launcher = _setup_launcher(exe, launch_fn=mock_launch, verifier=verifier)

            with patch("jarvis_lite.tools.application_registry.launcher.platform.system", return_value="Windows"), patch(
                "jarvis_lite.tools.application_registry.discovery.platform.system", return_value="Windows"
            ):
                res = launcher.open_application(ApplicationLaunchRequest("notepad"))
                self.assertEqual(res.status, ApplicationLaunchStatus.ALREADY_RUNNING_VERIFIED)
                mock_launch.assert_not_called()

                # Now simulate fresh launch failure
                verifier.observe_existing.return_value = ([], [])
                def fail_launch(**_kw):
                    raise ApplicationLaunchError("Access denied", "PERMISSION_DENIED")

                launcher2 = _setup_launcher(exe, launch_fn=fail_launch, verifier=verifier)
                res2 = launcher2.open_application(ApplicationLaunchRequest("notepad"))
                self.assertEqual(res2.status, ApplicationLaunchStatus.PERMISSION_DENIED)

    def test_resource_deferral_on_low_ram(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "notepad.exe"
            exe.write_bytes(b"MZ")
            mock_launch = MagicMock(return_value=111)
            launcher = _setup_launcher(exe, launch_fn=mock_launch)
            cfg = build_config_from_dict(get_default_config_dict())
            budget_mgr = ResourceBudgetManager(cfg.performance)

            low_snap = ResourceSnapshot(4096.0, 200.0, 30.0, 20.0, 50.0, 4)
            with patch("jarvis_lite.tools.application_registry.launcher.platform.system", return_value="Windows"), patch(
                "jarvis_lite.tools.application_registry.discovery.platform.system", return_value="Windows"
            ), patch("jarvis_lite.tools.application_registry.launcher.take_resource_snapshot", return_value=low_snap):
                res = launcher.open_application(
                    ApplicationLaunchRequest("notepad"),
                    resource_budget_manager=budget_mgr,
                )
            self.assertEqual(res.status, ApplicationLaunchStatus.RESOURCE_DEFERRED)
            mock_launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
