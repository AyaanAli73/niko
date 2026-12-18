"""Bounded, target-guarded Win32 mouse operations."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from jarvis_lite.tools.input_control.coordinates import (
    validate_desktop_point,
    window_client_to_screen,
)
from jarvis_lite.tools.input_control.emergency_stop import EmergencyStopController
from jarvis_lite.tools.input_control.errors import InputTargetError, InputValidationError
from jarvis_lite.tools.input_control.input_state import InputStateTracker
from jarvis_lite.tools.input_control.models import (
    CoordinateSpace,
    InputActionRequest,
    InputActionResult,
    InputActionStatus,
    InputOperation,
    InputVerificationLevel,
    MouseButton,
)
from jarvis_lite.tools.input_control.target_guard import InputTargetGuard
from jarvis_lite.tools.window_management.models import MonitorInfo, WindowInfo
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.windows_native.input_api import (
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
    MOUSEEVENTF_MIDDLEDOWN,
    MOUSEEVENTF_MIDDLEUP,
    MOUSEEVENTF_RIGHTDOWN,
    MOUSEEVENTF_RIGHTUP,
    WHEEL_DELTA,
    SendInputOutcome,
    win32_input_api,
)

_BUTTON_MAP = {
    MouseButton.LEFT: (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    MouseButton.RIGHT: (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    MouseButton.MIDDLE: (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


class MouseController:
    """Executes validated, bounded mouse operations with state tracking."""

    def __init__(
        self,
        *,
        monitors: MonitorDiscoveryService,
        target_guard: InputTargetGuard,
        emergency_stop: EmergencyStopController,
        get_cursor_fn: Callable[[], tuple[int, int] | None] | None = None,
        set_cursor_fn: Callable[[int, int], bool] | None = None,
        send_button_fn: Callable[..., SendInputOutcome] | None = None,
        send_wheel_fn: Callable[..., SendInputOutcome] | None = None,
        client_origin_fn: Callable[[int], tuple[int, int] | None] | None = None,
        dbl_click_ms_fn: Callable[[], int] | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._monitors = monitors
        self._guard = target_guard
        self._estop = emergency_stop
        self._get_cursor = get_cursor_fn or (lambda *a, **kw: win32_input_api.get_cursor_pos(*a, **kw))
        self._set_cursor = set_cursor_fn or (lambda *a, **kw: win32_input_api.set_cursor_pos(*a, **kw))
        self._send_button = send_button_fn or (
            lambda *a, **kw: win32_input_api.send_mouse_button(*a, **kw)
        )
        self._send_wheel = send_wheel_fn or (
            lambda *a, **kw: win32_input_api.send_mouse_wheel(*a, **kw)
        )
        self._client_origin = client_origin_fn or (
            lambda *a, **kw: win32_input_api.client_origin_on_screen(*a, **kw)
        )
        self._dbl_ms = dbl_click_ms_fn or (
            lambda *a, **kw: win32_input_api.get_double_click_time_ms(*a, **kw)
        )
        self._clock = clock_fn
        self._sleep = sleep_fn

    def _resolve_target_xy(
        self,
        request: InputActionRequest,
        monitors: list[MonitorInfo],
        failsafe_enabled: bool,
    ) -> tuple[int, int, WindowInfo | None]:
        args = request.arguments
        target_win: WindowInfo | None = None
        if request.target:
            target_win = self._guard.validate_named_target(
                request.target,
                require_foreground=False,
            )

        if request.coordinate_space == CoordinateSpace.WINDOW_CLIENT:
            if target_win is None:
                raise InputTargetError(
                    "Window-relative coordinates require a verified target window.",
                    "TARGET_NOT_FOUND",
                )
            origin = self._client_origin(target_win.native_handle)
            if origin is None:
                raise InputTargetError(
                    "Could not resolve client origin for target window.",
                    "TARGET_NOT_FOUND",
                )
            x, y = window_client_to_screen(int(args["x"]), int(args["y"]), origin[0], origin[1])
        else:
            x, y = int(args["x"]), int(args["y"])

        validate_desktop_point(x, y, monitors, failsafe_enabled=failsafe_enabled)
        return x, y, target_win

    def _move_smoothly(
        self,
        start_x: int,
        start_y: int,
        dest_x: int,
        dest_y: int,
        duration_sec: float,
        monitors: list[MonitorInfo],
        token: threading.Event | None,
        deadline: float,
    ) -> tuple[bool, bool]:
        """Move cursor in bounded steps; returns (completed, cancelled)."""
        dur = max(0.0, min(3.0, duration_sec))
        if dur <= 0.02:
            self._set_cursor(dest_x, dest_y)
            return True, False

        steps = max(2, min(30, int(dur / 0.02)))
        step_sleep = dur / steps
        for i in range(1, steps + 1):
            if (token is not None and token.is_set()) or self._estop.check_corner_failsafe(monitors, token):
                return False, True
            if self._clock() > deadline:
                return False, False
            nx = int(round(start_x + (dest_x - start_x) * (i / steps)))
            ny = int(round(start_y + (dest_y - start_y) * (i / steps)))
            self._set_cursor(nx, ny)
            if i < steps:
                self._sleep(step_sleep)
        return True, False

    def execute(
        self,
        request: InputActionRequest,
        state: InputStateTracker,
        *,
        max_click_count: int = 5,
        failsafe_enabled: bool = True,
        allow_cross_window_drag: bool = False,
    ) -> InputActionResult:
        monitors = self._monitors.list_monitors()
        token = request.cancellation_token
        deadline = self._clock() + max(0.5, request.timeout_seconds)

        if request.operation == InputOperation.MOUSE_POSITION:
            pos = self._get_cursor()
            if pos is None:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=None,
                    target_reference=None,
                    status=InputActionStatus.FAILED,
                    verification_level=InputVerificationLevel.UNVERIFIED,
                    safe_message="Could not retrieve current cursor position.",
                    error_code="CURSOR_POS_UNAVAILABLE",
                )
            from jarvis_lite.tools.input_control.coordinates import point_in_monitors

            mon = point_in_monitors(pos[0], pos[1], monitors)
            mon_id = mon.monitor_id if mon else "unknown"
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=mon_id,
                status=InputActionStatus.SUCCESS_VERIFIED,
                verification_level=InputVerificationLevel.CURSOR_POSITION_VERIFIED,
                observed_coordinates={"x": pos[0], "y": pos[1]},
                safe_message=f"Cursor ki current position X: {pos[0]}, Y: {pos[1]} hai (Monitor {mon_id}).",
            )

        if request.operation in {InputOperation.MOUSE_MOVE, InputOperation.MOUSE_MOVE_RELATIVE}:
            cur = self._get_cursor()
            if cur is None:
                raise InputValidationError("Could not read current cursor position.", "CURSOR_POS_UNAVAILABLE")

            if request.operation == InputOperation.MOUSE_MOVE_RELATIVE:
                dx = int(request.arguments.get("dx", 0))
                dy = int(request.arguments.get("dy", 0))
                if abs(dx) > 10000 or abs(dy) > 10000:
                    raise InputValidationError("Relative movement exceeds bounded limit.", "INVALID_COORDINATES")
                dest_x, dest_y = cur[0] + dx, cur[1] + dy
                validate_desktop_point(dest_x, dest_y, monitors, failsafe_enabled=failsafe_enabled)
            else:
                dest_x, dest_y, _ = self._resolve_target_xy(request, monitors, failsafe_enabled)

            if request.dry_run:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=None,
                    target_reference=request.target,
                    status=InputActionStatus.DRY_RUN_COMPLETED,
                    verification_level=InputVerificationLevel.NOT_EXECUTED,
                    requested_coordinates={"x": dest_x, "y": dest_y},
                    safe_message=f"Dry-run: mouse move to ({dest_x}, {dest_y}) validated. No cursor movement performed.",
                )

            ok, cancelled = self._move_smoothly(
                cur[0], cur[1], dest_x, dest_y, request.duration_seconds, monitors, token, deadline
            )
            obs = self._get_cursor()
            obs_dict = {"x": obs[0], "y": obs[1]} if obs else None
            if cancelled:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=None,
                    target_reference=request.target,
                    status=InputActionStatus.CANCELLED,
                    verification_level=InputVerificationLevel.PARTIALLY_EXECUTED,
                    requested_coordinates={"x": dest_x, "y": dest_y},
                    observed_coordinates=obs_dict,
                    cancellation_requested=True,
                    safe_message="Mouse movement cancelled.",
                )
            if not ok:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=None,
                    target_reference=request.target,
                    status=InputActionStatus.TIMEOUT,
                    verification_level=InputVerificationLevel.PARTIALLY_EXECUTED,
                    requested_coordinates={"x": dest_x, "y": dest_y},
                    observed_coordinates=obs_dict,
                    safe_message="Mouse movement timed out.",
                    error_code="TIMEOUT",
                )
            verified = obs is not None and abs(obs[0] - dest_x) <= 2 and abs(obs[1] - dest_y) <= 2
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=InputActionStatus.SUCCESS_VERIFIED if verified else InputActionStatus.INPUT_SUBMITTED,
                verification_level=(
                    InputVerificationLevel.CURSOR_POSITION_VERIFIED
                    if verified
                    else InputVerificationLevel.UNVERIFIED
                ),
                requested_coordinates={"x": dest_x, "y": dest_y},
                observed_coordinates=obs_dict,
                completed_units=1,
                side_effect_possible=True,
                safe_message=(
                    f"Mouse position ({dest_x}, {dest_y}) verified."
                    if verified
                    else f"Cursor move attempted to ({dest_x}, {dest_y}), observed {obs}."
                ),
            )

        if request.operation in {InputOperation.MOUSE_CLICK, InputOperation.MOUSE_DOUBLE_CLICK}:
            btn_raw = request.arguments.get("button", MouseButton.LEFT)
            button = btn_raw if isinstance(btn_raw, MouseButton) else MouseButton(str(btn_raw).upper())
            count = 2 if request.operation == InputOperation.MOUSE_DOUBLE_CLICK else int(request.arguments.get("count", 1))
            if count < 1 or count > max_click_count:
                raise InputValidationError(
                    f"Click count ({count}) must be between 1 and {max_click_count}.",
                    "INVALID_CLICK_COUNT",
                )

            has_coords = "x" in request.arguments and "y" in request.arguments
            target_win: WindowInfo | None = None
            if has_coords:
                cx, cy, target_win = self._resolve_target_xy(request, monitors, failsafe_enabled)
            else:
                cur = self._get_cursor()
                if cur is None:
                    raise InputValidationError("Could not read cursor position.", "CURSOR_POS_UNAVAILABLE")
                cx, cy = cur
                validate_desktop_point(cx, cy, monitors, failsafe_enabled=failsafe_enabled)
                if request.target:
                    target_win = self._guard.validate_named_target(request.target, require_foreground=False)

            # Inspect actual window under point (not just rectangular bounds!)
            self._guard.validate_point_target(cx, cy, expected_win=target_win)

            if request.dry_run:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=target_win.app_id if target_win else None,
                    target_reference=target_win.window_id if target_win else None,
                    status=InputActionStatus.DRY_RUN_COMPLETED,
                    verification_level=InputVerificationLevel.NOT_EXECUTED,
                    requested_coordinates={"x": cx, "y": cy},
                    safe_message=f"Dry-run: {button.value.lower()} click ({count}x) at ({cx}, {cy}) validated. No click executed.",
                )

            if has_coords:
                self._set_cursor(cx, cy)

            down_flag, up_flag = _BUTTON_MAP[button]
            submitted_total = 0
            completed = 0
            interval_s = (
                min(0.15, (self._dbl_ms() / 1000.0) * 0.25)
                if request.operation == InputOperation.MOUSE_DOUBLE_CLICK
                else 0.08
            )

            for i in range(count):
                if (token is not None and token.is_set()) or self._estop.check_corner_failsafe(monitors, token):
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id if target_win else None,
                        target_reference=target_win.window_id if target_win else None,
                        status=InputActionStatus.CANCELLED,
                        verification_level=InputVerificationLevel.PARTIALLY_EXECUTED if completed else InputVerificationLevel.NOT_EXECUTED,
                        requested_event_count=count * 2,
                        submitted_event_count=submitted_total,
                        completed_units=completed,
                        requested_coordinates={"x": cx, "y": cy},
                        cancellation_requested=True,
                        side_effect_possible=completed > 0,
                        safe_message="Click sequence cancelled.",
                    )
                if i > 0:
                    # Revalidate point target before subsequent click
                    self._guard.validate_point_target(cx, cy, expected_win=target_win)

                state.record_mouse_down(button)
                out_down = self._send_button(down_flag, up_flag, down=True, up=False)
                submitted_total += out_down.submitted
                if not out_down.success:
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id if target_win else None,
                        target_reference=target_win.window_id if target_win else None,
                        status=InputActionStatus.FAILED,
                        verification_level=InputVerificationLevel.PARTIALLY_EXECUTED if completed else InputVerificationLevel.NOT_EXECUTED,
                        requested_event_count=count * 2,
                        submitted_event_count=submitted_total,
                        completed_units=completed,
                        error_code="SEND_INPUT_FAILED",
                        safe_message="Native mouse button down submission failed.",
                    )
                out_up = self._send_button(down_flag, up_flag, down=False, up=True)
                submitted_total += out_up.submitted
                if out_up.success:
                    state.record_mouse_up(button)
                    completed += 1
                if i < count - 1:
                    self._sleep(interval_s)

            obs = self._get_cursor()
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=target_win.app_id if target_win else None,
                target_reference=target_win.window_id if target_win else None,
                status=InputActionStatus.INPUT_SUBMITTED,
                verification_level=InputVerificationLevel.INPUT_SUBMITTED,
                requested_event_count=count * 2,
                submitted_event_count=submitted_total,
                completed_units=completed,
                requested_coordinates={"x": cx, "y": cy},
                observed_coordinates={"x": obs[0], "y": obs[1]} if obs else None,
                side_effect_possible=True,
                safe_message=f"Sir, {button.value.lower()} click input ({completed}x) bhej diya hai.",
            )

        if request.operation == InputOperation.MOUSE_SCROLL:
            direction = str(request.arguments.get("direction", "down")).lower()
            steps = int(request.arguments.get("steps", 3))
            if direction not in {"up", "down", "left", "right"}:
                raise InputValidationError(f"Unsupported scroll direction '{direction}'.", "INVALID_SCROLL_DIRECTION")
            if steps < 1 or steps > 20:
                raise InputValidationError("Scroll steps must be between 1 and 20.", "INVALID_SCROLL_AMOUNT")

            target_win = None
            if request.target:
                target_win = self._guard.validate_named_target(request.target, require_foreground=False)

            if request.dry_run:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=target_win.app_id if target_win else None,
                    target_reference=target_win.window_id if target_win else None,
                    status=InputActionStatus.DRY_RUN_COMPLETED,
                    verification_level=InputVerificationLevel.NOT_EXECUTED,
                    safe_message=f"Dry-run: scroll {direction} {steps} wheel steps validated. No scrolling performed.",
                )

            horizontal = direction in {"left", "right"}
            sign = 1 if direction in {"up", "right"} else -1
            submitted = 0
            completed = 0
            for _ in range(steps):
                if token is not None and token.is_set():
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id if target_win else None,
                        target_reference=target_win.window_id if target_win else None,
                        status=InputActionStatus.CANCELLED,
                        verification_level=InputVerificationLevel.PARTIALLY_EXECUTED if completed else InputVerificationLevel.NOT_EXECUTED,
                        requested_event_count=steps,
                        submitted_event_count=submitted,
                        completed_units=completed,
                        cancellation_requested=True,
                        side_effect_possible=completed > 0,
                        safe_message="Scroll cancelled.",
                    )
                out = self._send_wheel(sign * WHEEL_DELTA, horizontal=horizontal)
                submitted += out.submitted
                if out.success:
                    completed += 1
                else:
                    break
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=target_win.app_id if target_win else None,
                target_reference=target_win.window_id if target_win else None,
                status=InputActionStatus.INPUT_SUBMITTED if completed == steps else InputActionStatus.PARTIAL_EXECUTION,
                verification_level=InputVerificationLevel.INPUT_SUBMITTED,
                requested_event_count=steps,
                submitted_event_count=submitted,
                completed_units=completed,
                side_effect_possible=completed > 0,
                safe_message=f"Scroll {direction} ({completed} wheel steps) submitted.",
            )

        if request.operation == InputOperation.MOUSE_DRAG:
            sx, sy = int(request.arguments["start_x"]), int(request.arguments["start_y"])
            ex, ey = int(request.arguments["end_x"]), int(request.arguments["end_y"])
            validate_desktop_point(sx, sy, monitors, failsafe_enabled=failsafe_enabled)
            validate_desktop_point(ex, ey, monitors, failsafe_enabled=failsafe_enabled)

            start_hwnd = self._guard.validate_point_target(sx, sy)
            end_hwnd = self._guard.validate_point_target(ex, ey)
            if not allow_cross_window_drag and start_hwnd != end_hwnd:
                raise InputTargetError(
                    "Cross-window dragging is disabled by security policy; start and end points must be in the same window.",
                    "CROSS_WINDOW_DRAG_FORBIDDEN",
                )

            if request.dry_run:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=None,
                    target_reference=None,
                    status=InputActionStatus.DRY_RUN_COMPLETED,
                    verification_level=InputVerificationLevel.NOT_EXECUTED,
                    requested_coordinates={"x": ex, "y": ey},
                    safe_message=f"Dry-run: same-window drag from ({sx}, {sy}) to ({ex}, {ey}) validated. No drag performed.",
                )

            self._set_cursor(sx, sy)
            state.record_mouse_down(MouseButton.LEFT)
            out_down = self._send_button(MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, down=True, up=False)
            if not out_down.success:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=None,
                    target_reference=None,
                    status=InputActionStatus.FAILED,
                    verification_level=InputVerificationLevel.NOT_EXECUTED,
                    error_code="SEND_INPUT_FAILED",
                    safe_message="Drag failed to press left mouse button.",
                )
            ok, cancelled = self._move_smoothly(
                sx, sy, ex, ey, max(0.1, min(5.0, request.duration_seconds)), monitors, token, deadline
            )
            out_up = self._send_button(MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, down=False, up=True)
            if out_up.success:
                state.record_mouse_up(MouseButton.LEFT)
            obs = self._get_cursor()
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=None,
                status=InputActionStatus.CANCELLED if cancelled else (InputActionStatus.INPUT_SUBMITTED if ok else InputActionStatus.TIMEOUT),
                verification_level=InputVerificationLevel.CURSOR_POSITION_VERIFIED if (ok and obs) else InputVerificationLevel.PARTIALLY_EXECUTED,
                requested_event_count=2,
                submitted_event_count=out_down.submitted + out_up.submitted,
                completed_units=1 if ok else 0,
                requested_coordinates={"x": ex, "y": ey},
                observed_coordinates={"x": obs[0], "y": obs[1]} if obs else None,
                cancellation_requested=cancelled,
                side_effect_possible=True,
                safe_message="Mouse drag cancelled; button released." if cancelled else f"Mouse drag to ({ex}, {ey}) submitted.",
            )

        raise InputValidationError(f"Unsupported mouse operation: {request.operation}", "UNSUPPORTED_OPERATION")
