"""Bounded process and visible-window verification for launched applications."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from jarvis_lite.tools.application_registry.models import (
    ApplicationDefinition,
    ApplicationLaunchStatus,
    ProcessRecord,
    WindowObservation,
)
from jarvis_lite.tools.application_registry.windows.process_reader import (
    find_matching_processes,
)
from jarvis_lite.tools.application_registry.windows.window_reader import (
    find_visible_windows_for_pids,
)


@dataclass(frozen=True)
class VerificationOutcome:
    status: ApplicationLaunchStatus
    verified_pids: list[int]
    verified_window_ids: list[int]
    evidence: list[str]
    cancelled: bool = False
    timed_out: bool = False


class LaunchVerifier:
    """Verifies launched applications via bounded process and window observation."""

    def __init__(
        self,
        *,
        process_finder: Callable[..., list[ProcessRecord]] = find_matching_processes,
        window_finder: Callable[[set[int]], list[WindowObservation]] = find_visible_windows_for_pids,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._find_processes = process_finder
        self._find_windows = window_finder
        self._clock = clock_fn
        self._sleep = sleep_fn

    def observe_existing(
        self,
        definition: ApplicationDefinition,
        *,
        executable_path: str | None = None,
    ) -> tuple[list[ProcessRecord], list[WindowObservation]]:
        procs = self._find_processes(
            definition.expected_process_names,
            expected_exe_path=None,  # Name match for broker/packaged apps too
        )
        # Filter strict exe path only when exe_path is available on proc and not a broker/calc stub
        if executable_path and definition.expected_executable_names == definition.expected_process_names:
            filtered: list[ProcessRecord] = []
            for p in procs:
                if p.exe_path is None:
                    filtered.append(p)
                elif p.exe_path.lower() == executable_path.lower():
                    filtered.append(p)
            procs = filtered
        pids = {p.pid for p in procs}
        windows = self._find_windows(pids) if pids else []
        return procs, windows

    def verify_launch(
        self,
        definition: ApplicationDefinition,
        *,
        launched_pid: int | None,
        pre_launch_pids: set[int],
        executable_path: str | None,
        timeout_seconds: float,
        poll_interval_seconds: float,
        require_window: bool = True,
        cancellation_token: threading.Event | None = None,
    ) -> VerificationOutcome:
        deadline = self._clock() + max(0.5, timeout_seconds)
        evidence: list[str] = []
        if launched_pid is not None:
            evidence.append(f"spawned_pid:{launched_pid}")

        last_pids: list[int] = []
        last_windows: list[int] = []

        while True:
            if cancellation_token is not None and cancellation_token.is_set():
                return VerificationOutcome(
                    status=ApplicationLaunchStatus.CANCELLED,
                    verified_pids=last_pids,
                    verified_window_ids=last_windows,
                    evidence=evidence + ["verification_cancelled"],
                    cancelled=True,
                )

            procs, windows = self.observe_existing(
                definition, executable_path=executable_path
            )
            new_or_all = [p for p in procs if p.pid not in pre_launch_pids] or procs
            last_pids = [p.pid for p in new_or_all]
            last_windows = [w.hwnd for w in windows]

            if last_pids and (not require_window or not definition.verify_window or last_windows):
                ev = list(evidence)
                ev.append(f"matched_pids:{len(last_pids)}")
                if last_windows:
                    ev.append(f"visible_windows:{len(last_windows)}")
                return VerificationOutcome(
                    status=ApplicationLaunchStatus.LAUNCHED_VERIFIED,
                    verified_pids=last_pids,
                    verified_window_ids=last_windows,
                    evidence=ev,
                )

            if self._clock() >= deadline:
                break

            self._sleep(min(poll_interval_seconds, max(0.05, deadline - self._clock())))

        if last_pids:
            return VerificationOutcome(
                status=ApplicationLaunchStatus.RUNNING_NO_WINDOW_VERIFIED,
                verified_pids=last_pids,
                verified_window_ids=[],
                evidence=evidence + [f"matched_pids:{len(last_pids)}", "no_visible_window"],
                timed_out=True,
            )

        return VerificationOutcome(
            status=ApplicationLaunchStatus.LAUNCH_UNVERIFIED,
            verified_pids=[],
            verified_window_ids=[],
            evidence=evidence + ["no_matching_process_or_window"],
            timed_out=True,
        )
