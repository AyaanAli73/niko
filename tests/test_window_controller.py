"""Unit tests for WindowController (dry-run, confirmation gate, already-in-state, disabled)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
from jarvis_lite.tools.window_management.confirmation import ConfirmationManager
from jarvis_lite.tools.window_management.controller import WindowController
from jarvis_lite.tools.window_management.discovery import WindowDiscoveryService
from jarvis_lite.tools.window_management.models import (
    WindowActionRequest,
    WindowActionStatus,
    WindowOperation,
)
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.window_management.resolver import WindowTargetResolver
from jarvis_lite.tools.window_management.verification import (
    WindowActionVerifier,
    WindowVerifyOutcome,
)
from jarvis_lite.tools.windows_native.monitor_api import NativeMonitorRecord
from jarvis_lite.tools.windows_native.window_api import NativeWindowRecord


def _make_controller(
    *,
    minimized: bool = False,
    maximizable: bool = True,
    resizable: bool = True,
    verifier_status: WindowActionStatus = WindowActionStatus.SUCCESS_VERIFIED,
):
    reg = ApplicationRegistry()
    rec = NativeWindowRecord(
        101, 3001, "Notepad", "Notepad", True, minimized, False, False,
        (100, 100, 900, 700), 0, False, resizable, maximizable,
    )
    mon = NativeMonitorRecord(1, "D1", True, (0, 0, 1920, 1080), (0, 0, 1920, 1040))
    mons = MonitorDiscoveryService(monitor_enum_fn=lambda: [mon], monitor_for_hwnd_fn=lambda _h: 1)
    disc = WindowDiscoveryService(
        app_registry=reg,
        monitor_service=mons,
        enum_windows_fn=lambda: [rec],
        foreground_hwnd_fn=lambda: 101,
        proc_info_fn=lambda _p: ("Notepad.exe", 10.0),
    )
    res = WindowTargetResolver(discovery=disc, app_resolver=ApplicationResolver(reg))
    confs = ConfirmationManager()
    verifier = MagicMock(spec=WindowActionVerifier)
    verifier.verify.return_value = WindowVerifyOutcome(
        status=verifier_status, state_after="MINIMIZED", observed_bounds=None, evidence=["ok"]
    )
    show_fn = MagicMock(return_value=True)
    fg_fn = MagicMock(return_value=True)
    pos_fn = MagicMock(return_value=True)
    close_fn = MagicMock(return_value=True)
    ctrl = WindowController(
        resolver=res,
        monitors=mons,
        confirmations=confs,
        verifier=verifier,
        show_window_fn=show_fn,
        set_foreground_fn=fg_fn,
        set_window_pos_fn=pos_fn,
        post_close_fn=close_fn,
        revalidate_fn=lambda _snap: None,
    )
    return ctrl, confs, show_fn, close_fn


class TestWindowController(unittest.TestCase):
    def test_dry_run_and_already_minimized_do_not_call_win32(self) -> None:
        ctrl, _, show_fn, _ = _make_controller(minimized=False)
        with patch("jarvis_lite.tools.window_management.controller.platform.system", return_value="Windows"):
            dry = ctrl.execute(WindowActionRequest(WindowOperation.MINIMIZE, "notepad", dry_run=True))
        self.assertEqual(dry.status, WindowActionStatus.DRY_RUN_COMPLETED)
        show_fn.assert_not_called()

        ctrl2, _, show_fn2, _ = _make_controller(minimized=True)
        with patch("jarvis_lite.tools.window_management.controller.platform.system", return_value="Windows"):
            alr = ctrl2.execute(WindowActionRequest(WindowOperation.MINIMIZE, "notepad"))
        self.assertEqual(alr.status, WindowActionStatus.ALREADY_IN_REQUESTED_STATE)
        show_fn2.assert_not_called()

    def test_close_requires_confirmation_then_executes_once(self) -> None:
        ctrl, _, _, close_fn = _make_controller()
        with patch("jarvis_lite.tools.window_management.controller.platform.system", return_value="Windows"):
            req1 = ctrl.execute(WindowActionRequest(WindowOperation.CLOSE, "notepad", session_id="s1"))
            self.assertEqual(req1.status, WindowActionStatus.REQUIRES_CONFIRMATION)
            self.assertTrue(req1.confirmation_required)
            close_fn.assert_not_called()

            req2 = ctrl.execute(
                WindowActionRequest(
                    WindowOperation.CLOSE,
                    "notepad",
                    session_id="s1",
                    confirmation_reference=req1.confirmation_id,
                )
            )
            self.assertEqual(req2.status, WindowActionStatus.SUCCESS_VERIFIED)
            close_fn.assert_called_once_with(101)

    def test_non_resizable_and_disabled_rejected(self) -> None:
        ctrl, _, _, _ = _make_controller(resizable=False, maximizable=False)
        with patch("jarvis_lite.tools.window_management.controller.platform.system", return_value="Windows"):
            r_max = ctrl.execute(WindowActionRequest(WindowOperation.MAXIMIZE, "notepad"))
            r_res = ctrl.execute(WindowActionRequest(WindowOperation.RESIZE, "notepad", {"width": 500, "height": 500}))
            r_dis = ctrl.execute(WindowActionRequest(WindowOperation.FOCUS, "notepad"), window_management_enabled=False)
        self.assertEqual(r_max.status, WindowActionStatus.UNSUPPORTED_OPERATION)
        self.assertEqual(r_res.status, WindowActionStatus.UNSUPPORTED_OPERATION)
        self.assertEqual(r_dis.status, WindowActionStatus.PERMISSION_DENIED)


if __name__ == "__main__":
    unittest.main()
