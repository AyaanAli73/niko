"""Unit tests for LaunchVerifier bounded process and window verification."""

from __future__ import annotations

import threading
import unittest

from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
    ApplicationLaunchStatus,
    ProcessRecord,
    WindowObservation,
)
from jarvis_lite.tools.application_registry.verification import LaunchVerifier


def _defn() -> ApplicationDefinition:
    return ApplicationDefinition(
        app_id="notepad",
        display_name="Notepad",
        category=ApplicationCategory.PRODUCTIVITY,
        aliases=("notepad",),
        expected_executable_names=("notepad.exe",),
        expected_process_names=("notepad.exe",),
    )


class TestLaunchVerification(unittest.TestCase):
    def test_verified_process_and_visible_window(self) -> None:
        verifier = LaunchVerifier(
            process_finder=lambda *a, **k: [ProcessRecord(pid=501, name="notepad.exe")],
            window_finder=lambda pids: [WindowObservation(hwnd=9001, pid=501, is_visible=True)],
            sleep_fn=lambda _: None,
        )
        out = verifier.verify_launch(
            _defn(),
            launched_pid=501,
            pre_launch_pids=set(),
            executable_path=None,
            timeout_seconds=2.0,
            poll_interval_seconds=0.1,
        )
        self.assertEqual(out.status, ApplicationLaunchStatus.LAUNCHED_VERIFIED)
        self.assertEqual(out.verified_pids, [501])
        self.assertEqual(out.verified_window_ids, [9001])

    def test_background_process_without_window_and_timeout_unverified(self) -> None:
        now = 0.0

        def fake_clock() -> float:
            nonlocal now
            now += 0.5
            return now

        v_no_win = LaunchVerifier(
            process_finder=lambda *a, **k: [ProcessRecord(pid=502, name="notepad.exe")],
            window_finder=lambda _: [],
            clock_fn=fake_clock,
            sleep_fn=lambda _: None,
        )
        out = v_no_win.verify_launch(
            _defn(),
            launched_pid=502,
            pre_launch_pids=set(),
            executable_path=None,
            timeout_seconds=1.0,
            poll_interval_seconds=0.1,
        )
        self.assertEqual(out.status, ApplicationLaunchStatus.RUNNING_NO_WINDOW_VERIFIED)

        now = 0.0
        v_none = LaunchVerifier(
            process_finder=lambda *a, **k: [],
            window_finder=lambda _: [],
            clock_fn=fake_clock,
            sleep_fn=lambda _: None,
        )
        out2 = v_none.verify_launch(
            _defn(),
            launched_pid=503,
            pre_launch_pids=set(),
            executable_path=None,
            timeout_seconds=1.0,
            poll_interval_seconds=0.1,
        )
        self.assertEqual(out2.status, ApplicationLaunchStatus.LAUNCH_UNVERIFIED)

    def test_cancellation_during_verification(self) -> None:
        token = threading.Event()
        token.set()
        verifier = LaunchVerifier(
            process_finder=lambda *a, **k: [],
            window_finder=lambda _: [],
        )
        out = verifier.verify_launch(
            _defn(),
            launched_pid=504,
            pre_launch_pids=set(),
            executable_path=None,
            timeout_seconds=5.0,
            poll_interval_seconds=0.1,
            cancellation_token=token,
        )
        self.assertEqual(out.status, ApplicationLaunchStatus.CANCELLED)


if __name__ == "__main__":
    unittest.main()
