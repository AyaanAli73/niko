"""Post-action window state and bounds verification."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from jarvis_lite.tools.window_management.models import (
    TargetIdentitySnapshot,
    WindowActionStatus,
    WindowBounds,
    WindowOperation,
    WindowState,
)
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.window_management.positioning import bounds_within_tolerance
from jarvis_lite.tools.windows_native.window_api import (
    NativeWindowRecord,
    win32_window_api,
)


@dataclass(frozen=True)
class WindowVerifyOutcome:
    status: WindowActionStatus
    state_after: str | None
    observed_bounds: WindowBounds | None
    evidence: list[str]
    cancelled: bool = False


class WindowActionVerifier:
    """Verifies resulting window state/bounds/closure within a bounded monotonic timeout."""

    def __init__(
        self,
        *,
        inspect_hwnd_fn: Callable[[int], NativeWindowRecord | None] = win32_window_api.inspect_hwnd,
        is_window_fn: Callable[[int], bool] = win32_window_api.is_window,
        foreground_hwnd_fn: Callable[[], int | None] = win32_window_api.get_foreground_hwnd,
        monitor_service: MonitorDiscoveryService | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._inspect = inspect_hwnd_fn
        self._is_window = is_window_fn
        self._get_fg = foreground_hwnd_fn
        self._monitors = monitor_service or MonitorDiscoveryService()
        self._clock = clock_fn
        self._sleep = sleep_fn

    def verify(
        self,
        operation: WindowOperation,
        identity: TargetIdentitySnapshot,
        *,
        expected_bounds: WindowBounds | None = None,
        expected_monitor_index: int | None = None,
        timeout_seconds: float = 3.0,
        poll_interval_seconds: float = 0.15,
        cancellation_token: threading.Event | None = None,
    ) -> WindowVerifyOutcome:
        deadline = self._clock() + max(0.3, timeout_seconds)
        hwnd = identity.native_handle

        while True:
            if cancellation_token is not None and cancellation_token.is_set():
                return WindowVerifyOutcome(
                    status=WindowActionStatus.CANCELLED,
                    state_after=None,
                    observed_bounds=None,
                    evidence=["verification_cancelled"],
                    cancelled=True,
                )

            if operation == WindowOperation.CLOSE:
                if not self._is_window(hwnd):
                    return WindowVerifyOutcome(
                        status=WindowActionStatus.SUCCESS_VERIFIED,
                        state_after=WindowState.CLOSED.value,
                        observed_bounds=None,
                        evidence=["target_identity_verified", "hwnd_closed"],
                    )
                rec = self._inspect(hwnd)
                if rec is None or not rec.visible:
                    return WindowVerifyOutcome(
                        status=WindowActionStatus.SUCCESS_VERIFIED,
                        state_after=WindowState.CLOSED.value,
                        observed_bounds=None,
                        evidence=["target_identity_verified", "window_hidden_or_closed"],
                    )
            else:
                rec = self._inspect(hwnd)
                if rec is None:
                    return WindowVerifyOutcome(
                        status=WindowActionStatus.TARGET_STALE,
                        state_after=WindowState.CLOSED.value,
                        observed_bounds=None,
                        evidence=["target_disappeared_during_verification"],
                    )

                obs_bounds = WindowBounds(*rec.rect)
                state_str = (
                    WindowState.MINIMIZED.value
                    if rec.minimized
                    else (WindowState.MAXIMIZED.value if rec.maximized else WindowState.NORMAL.value)
                )

                if operation == WindowOperation.FOCUS:
                    fg = self._get_fg()
                    if fg == hwnd:
                        return WindowVerifyOutcome(
                            status=WindowActionStatus.SUCCESS_VERIFIED,
                            state_after=state_str,
                            observed_bounds=obs_bounds,
                            evidence=["target_identity_verified", "foreground_hwnd_matched"],
                        )
                elif operation == WindowOperation.MINIMIZE:
                    if rec.minimized:
                        return WindowVerifyOutcome(
                            status=WindowActionStatus.SUCCESS_VERIFIED,
                            state_after=WindowState.MINIMIZED.value,
                            observed_bounds=obs_bounds,
                            evidence=["target_identity_verified", "minimized_state_observed"],
                        )
                elif operation == WindowOperation.MAXIMIZE:
                    if rec.maximized:
                        return WindowVerifyOutcome(
                            status=WindowActionStatus.SUCCESS_VERIFIED,
                            state_after=WindowState.MAXIMIZED.value,
                            observed_bounds=obs_bounds,
                            evidence=["target_identity_verified", "maximized_state_observed"],
                        )
                elif operation == WindowOperation.RESTORE:
                    if not rec.minimized and not rec.maximized:
                        return WindowVerifyOutcome(
                            status=WindowActionStatus.SUCCESS_VERIFIED,
                            state_after=WindowState.NORMAL.value,
                            observed_bounds=obs_bounds,
                            evidence=["target_identity_verified", "normal_state_observed"],
                        )
                elif operation in {WindowOperation.MOVE, WindowOperation.RESIZE, WindowOperation.PLACE}:
                    if expected_bounds and bounds_within_tolerance(obs_bounds, expected_bounds):
                        return WindowVerifyOutcome(
                            status=WindowActionStatus.SUCCESS_VERIFIED,
                            state_after=state_str,
                            observed_bounds=obs_bounds,
                            evidence=["target_identity_verified", "bounds_verified_within_tolerance"],
                        )
                elif operation == WindowOperation.MOVE_TO_MONITOR:
                    mon = self._monitors.find_monitor_for_hwnd(hwnd)
                    if mon is not None and expected_monitor_index is not None and mon.index == expected_monitor_index:
                        return WindowVerifyOutcome(
                            status=WindowActionStatus.SUCCESS_VERIFIED,
                            state_after=state_str,
                            observed_bounds=obs_bounds,
                            evidence=["target_identity_verified", f"monitor_M{mon.index}_verified"],
                        )

            if self._clock() >= deadline:
                break
            self._sleep(min(poll_interval_seconds, max(0.05, deadline - self._clock())))

        # Timed out: return latest honest state
        final_rec = self._inspect(hwnd)
        final_bounds = WindowBounds(*final_rec.rect) if final_rec else None
        if operation == WindowOperation.CLOSE:
            return WindowVerifyOutcome(
                status=WindowActionStatus.WAITING_FOR_USER,
                state_after=WindowState.NORMAL.value if final_rec else None,
                observed_bounds=final_bounds,
                evidence=["close_requested", "window_still_open_possible_save_dialog"],
            )
        if operation == WindowOperation.FOCUS:
            return WindowVerifyOutcome(
                status=WindowActionStatus.ACTION_REQUESTED_UNVERIFIED,
                state_after=None,
                observed_bounds=final_bounds,
                evidence=["set_foreground_called", "windows_denied_or_delayed_foreground"],
            )
        if operation in {WindowOperation.MOVE, WindowOperation.RESIZE, WindowOperation.PLACE} and final_bounds:
            return WindowVerifyOutcome(
                status=WindowActionStatus.ACTION_REQUESTED_UNVERIFIED,
                state_after=None,
                observed_bounds=final_bounds,
                evidence=["set_window_pos_called", "observed_bounds_differ_from_requested"],
            )
        return WindowVerifyOutcome(
            status=WindowActionStatus.ACTION_REQUESTED_UNVERIFIED,
            state_after=None,
            observed_bounds=final_bounds,
            evidence=["action_requested", "state_change_not_confirmed_before_timeout"],
        )
