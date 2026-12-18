"""Window action controller enforcing validation, confirmation, and verification."""

from __future__ import annotations

import logging
import platform
import time
from collections.abc import Callable

from jarvis_lite.tools.window_management.confirmation import ConfirmationManager
from jarvis_lite.tools.window_management.errors import (
    WindowConfirmationError,
    WindowValidationError,
)
from jarvis_lite.tools.window_management.models import (
    PlacementPreset,
    WindowActionRequest,
    WindowActionResult,
    WindowActionStatus,
    WindowBounds,
    WindowOperation,
    WindowState,
)
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.window_management.positioning import (
    calculate_monitor_transfer_bounds,
    calculate_preset_bounds,
)
from jarvis_lite.tools.window_management.resolver import WindowTargetResolver
from jarvis_lite.tools.window_management.validation import (
    ensure_bounds_visible_on_work_area,
    revalidate_target_identity,
    validate_move_coordinates,
    validate_resize_dimensions,
    validate_window_eligible,
)
from jarvis_lite.tools.window_management.verification import WindowActionVerifier
from jarvis_lite.tools.windows_native.window_api import (
    SW_MAXIMIZE,
    SW_MINIMIZE,
    SW_RESTORE,
    SWP_NOMOVE,
    SWP_NOSIZE,
    SWP_NOZORDER,
    win32_window_api,
)


class WindowController:
    """Executes validated, bounded Win32 window operations."""

    def __init__(
        self,
        *,
        resolver: WindowTargetResolver,
        monitors: MonitorDiscoveryService,
        confirmations: ConfirmationManager,
        verifier: WindowActionVerifier | None = None,
        show_window_fn: Callable[[int, int], bool] = win32_window_api.show_window,
        set_foreground_fn: Callable[[int], bool] = win32_window_api.set_foreground,
        set_window_pos_fn: Callable[[int, int, int, int, int, int], bool] = win32_window_api.set_window_pos,
        post_close_fn: Callable[[int], bool] = win32_window_api.post_close,
        revalidate_fn: Callable[..., None] = revalidate_target_identity,
        logger: logging.Logger | None = None,
    ) -> None:
        self._resolver = resolver
        self._monitors = monitors
        self._confirmations = confirmations
        self._verifier = verifier or WindowActionVerifier(monitor_service=monitors)
        self._show_window = show_window_fn
        self._set_foreground = set_foreground_fn
        self._set_pos = set_window_pos_fn
        self._post_close = post_close_fn
        self._revalidate = revalidate_fn
        self._logger = logger or logging.getLogger("jarvis_lite.tools.windows")

    def execute(
        self,
        request: WindowActionRequest,
        *,
        automation_enabled: bool = True,
        window_management_enabled: bool = True,
        wm_section_enabled: bool = True,
        op_flags: dict[str, bool] | None = None,
        require_close_confirmation: bool = True,
        require_verified_identity: bool = True,
        allow_protected_windows: bool = False,
        poll_interval_ms: int = 150,
        language: str = "english",
        address_user_as: str = "sir",
    ) -> WindowActionResult:
        start = time.perf_counter()

        def _elapsed() -> float:
            return round((time.perf_counter() - start) * 1000.0, 2)

        if request.cancellation_token is not None and request.cancellation_token.is_set():
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=None,
                target_reference=request.target,
                status=WindowActionStatus.CANCELLED,
                message="Window operation cancelled before execution.",
                duration_ms=_elapsed(),
                error_code="CANCELLED_BEFORE_EXECUTION",
            )

        if platform.system() != "Windows":
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=None,
                target_reference=request.target,
                status=WindowActionStatus.UNSUPPORTED_OPERATION,
                message="Window management is only supported on Windows.",
                duration_ms=_elapsed(),
                error_code="UNSUPPORTED_PLATFORM",
            )

        if not (automation_enabled and window_management_enabled and wm_section_enabled):
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=None,
                target_reference=request.target,
                status=WindowActionStatus.PERMISSION_DENIED,
                message="Window management is disabled in configuration.",
                duration_ms=_elapsed(),
                error_code="WINDOW_MANAGEMENT_DISABLED",
            )

        flags = op_flags or {}
        op_flag_map = {
            WindowOperation.FOCUS: "focus_enabled",
            WindowOperation.MINIMIZE: "minimize_enabled",
            WindowOperation.MAXIMIZE: "maximize_enabled",
            WindowOperation.RESTORE: "restore_enabled",
            WindowOperation.MOVE: "positioning_enabled",
            WindowOperation.RESIZE: "positioning_enabled",
            WindowOperation.PLACE: "positioning_enabled",
            WindowOperation.MOVE_TO_MONITOR: "positioning_enabled",
            WindowOperation.CLOSE: "close_enabled",
        }
        flag_name = op_flag_map.get(request.operation)
        if flag_name and not flags.get(flag_name, True):
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=None,
                target_reference=request.target,
                status=WindowActionStatus.PERMISSION_DENIED,
                message=f"Window operation '{request.operation.value}' is disabled in configuration.",
                duration_ms=_elapsed(),
                error_code="OPERATION_DISABLED",
            )

        res = self._resolver.resolve(request.target, operation=request.operation)
        if not res.resolved or res.window is None:
            status = (
                WindowActionStatus.TARGET_AMBIGUOUS
                if res.error_code == "TARGET_AMBIGUOUS"
                else (
                    WindowActionStatus.TARGET_STALE
                    if res.error_code == "SELECTION_EXPIRED"
                    else WindowActionStatus.TARGET_NOT_FOUND
                )
            )
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=None,
                target_reference=request.target,
                status=status,
                message=res.message,
                duration_ms=_elapsed(),
                error_code=res.error_code,
                candidates=[c.to_dict(include_title=False) for c in res.candidates],
            )

        win = res.window
        try:
            validate_window_eligible(
                win,
                allow_protected=allow_protected_windows,
                require_verified_identity=require_verified_identity,
            )
        except WindowValidationError as exc:
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=win.app_id,
                target_reference=win.window_id,
                status=WindowActionStatus.TARGET_RESTRICTED,
                message=str(exc),
                duration_ms=_elapsed(),
                error_code=exc.error_code,
            )

        # Validate operation-specific preconditions & compute target bounds
        expected_bounds: WindowBounds | None = None
        expected_mon_idx: int | None = None
        warnings: list[str] = []

        if request.operation == WindowOperation.MINIMIZE and win.minimized:
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=win.app_id,
                target_reference=win.window_id,
                status=WindowActionStatus.ALREADY_IN_REQUESTED_STATE,
                message=f"{win.app_display_name} is already minimized, {address_user_as}.",
                state_before=win.state.value,
                state_after=win.state.value,
                duration_ms=_elapsed(),
            )
        if request.operation == WindowOperation.MAXIMIZE:
            if not win.is_maximizable:
                return WindowActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    app_id=win.app_id,
                    target_reference=win.window_id,
                    status=WindowActionStatus.UNSUPPORTED_OPERATION,
                    message=f"{win.app_display_name} window does not support maximization.",
                    state_before=win.state.value,
                    duration_ms=_elapsed(),
                    error_code="NOT_MAXIMIZABLE",
                )
            if win.maximized:
                return WindowActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    app_id=win.app_id,
                    target_reference=win.window_id,
                    status=WindowActionStatus.ALREADY_IN_REQUESTED_STATE,
                    message=f"{win.app_display_name} is already maximized, {address_user_as}.",
                    state_before=win.state.value,
                    state_after=win.state.value,
                    duration_ms=_elapsed(),
                )
        if request.operation == WindowOperation.RESTORE and win.state == WindowState.NORMAL:
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=win.app_id,
                target_reference=win.window_id,
                status=WindowActionStatus.ALREADY_IN_REQUESTED_STATE,
                message=f"{win.app_display_name} is already in normal restored state.",
                state_before=win.state.value,
                state_after=win.state.value,
                duration_ms=_elapsed(),
            )

        try:
            if request.operation == WindowOperation.MOVE:
                x, y = validate_move_coordinates(
                    request.arguments.get("x"), request.arguments.get("y")
                )
                mon = self._monitors.find_monitor_for_hwnd(win.native_handle)
                raw_b = WindowBounds(x, y, x + win.bounds.width, y + win.bounds.height)
                expected_bounds = (
                    ensure_bounds_visible_on_work_area(raw_b, mon.work_area)
                    if mon
                    else raw_b
                )
            elif request.operation == WindowOperation.RESIZE:
                if not win.is_resizable:
                    return WindowActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        app_id=win.app_id,
                        target_reference=win.window_id,
                        status=WindowActionStatus.UNSUPPORTED_OPERATION,
                        message=f"{win.app_display_name} window is fixed-size and cannot be resized.",
                        duration_ms=_elapsed(),
                        error_code="NOT_RESIZABLE",
                    )
                w, h = validate_resize_dimensions(
                    request.arguments.get("width"), request.arguments.get("height")
                )
                expected_bounds = WindowBounds(
                    win.bounds.left, win.bounds.top, win.bounds.left + w, win.bounds.top + h
                )
            elif request.operation == WindowOperation.PLACE:
                if not win.is_resizable:
                    return WindowActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        app_id=win.app_id,
                        target_reference=win.window_id,
                        status=WindowActionStatus.UNSUPPORTED_OPERATION,
                        message=f"{win.app_display_name} window is not resizable for placement presets.",
                        duration_ms=_elapsed(),
                        error_code="NOT_RESIZABLE",
                    )
                preset_val = request.arguments.get("preset")
                preset = (
                    preset_val
                    if isinstance(preset_val, PlacementPreset)
                    else PlacementPreset(str(preset_val).upper())
                )
                mon = self._monitors.find_monitor_for_hwnd(win.native_handle)
                if mon is None:
                    return WindowActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        app_id=win.app_id,
                        target_reference=win.window_id,
                        status=WindowActionStatus.FAILED,
                        message="Could not determine target monitor work area.",
                        duration_ms=_elapsed(),
                        error_code="MONITOR_UNAVAILABLE",
                    )
                expected_bounds = calculate_preset_bounds(preset, mon.work_area, win.bounds)
            elif request.operation == WindowOperation.MOVE_TO_MONITOR:
                mons = self._monitors.list_monitors()
                if len(mons) <= 1 and str(request.arguments.get("monitor", "")).strip() not in {"1", "primary", "M1"}:
                    return WindowActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        app_id=win.app_id,
                        target_reference=win.window_id,
                        status=WindowActionStatus.FAILED,
                        message=f"{address_user_as.capitalize()}, mujhe abhi sirf ek monitor available dikh raha hai.",
                        duration_ms=_elapsed(),
                        error_code="SINGLE_MONITOR_ONLY",
                    )
                dest_mon = self._monitors.resolve_monitor(request.arguments.get("monitor", 1))
                if dest_mon is None:
                    return WindowActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        app_id=win.app_id,
                        target_reference=win.window_id,
                        status=WindowActionStatus.INVALID_ARGUMENT,
                        message="Requested monitor was not found.",
                        duration_ms=_elapsed(),
                        error_code="MONITOR_NOT_FOUND",
                    )
                expected_mon_idx = dest_mon.index
                expected_bounds = calculate_monitor_transfer_bounds(win.bounds, dest_mon)
        except (WindowValidationError, ValueError) as exc:
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=win.app_id,
                target_reference=win.window_id,
                status=WindowActionStatus.INVALID_ARGUMENT,
                message=str(exc),
                duration_ms=_elapsed(),
                error_code=getattr(exc, "error_code", "INVALID_ARGUMENT"),
            )

        # Dry-run returns planned action without mutating desktop
        if request.dry_run:
            conf_req = request.operation == WindowOperation.CLOSE and require_close_confirmation
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=win.app_id,
                target_reference=win.window_id,
                status=WindowActionStatus.DRY_RUN_COMPLETED,
                message=f"Dry-run completed for {request.operation.value} on {win.app_display_name} ({win.window_id}). No window was modified.",
                state_before=win.state.value,
                requested_bounds=expected_bounds.to_dict() if expected_bounds else None,
                verification_evidence=["target_identity_validated", "dry_run_no_mutation"],
                duration_ms=_elapsed(),
                confirmation_required=conf_req,
                side_effect_possible=False,
            )

        # Confirmation gate for graceful close
        identity = win.to_identity_snapshot()
        if request.operation == WindowOperation.CLOSE and require_close_confirmation:
            if not request.confirmation_reference:
                pending = self._confirmations.create_pending(
                    session_id=request.session_id,
                    operation=WindowOperation.CLOSE,
                    identity=identity,
                    app_id=win.app_id,
                    display_name=win.app_display_name,
                    target_reference=win.window_id,
                    reason="Application may contain unsaved work.",
                )
                msg = (
                    f"{address_user_as.capitalize()}, {win.app_display_name} mein unsaved work ho sakta hai. "
                    "Kya aap is window ko close karna chahte hain? (yes/no)"
                    if language == "hinglish"
                    else f"Please confirm that you want to close {win.app_display_name} ({win.window_id}); it may contain unsaved work. (yes/no)"
                )
                return WindowActionResult(
                    request_id=request.request_id,
                    operation=WindowOperation.CLOSE,
                    app_id=win.app_id,
                    target_reference=win.window_id,
                    status=WindowActionStatus.REQUIRES_CONFIRMATION,
                    message=msg,
                    state_before=win.state.value,
                    duration_ms=_elapsed(),
                    confirmation_required=True,
                    confirmation_id=pending.confirmation_id,
                    side_effect_possible=False,
                )
            try:
                self._confirmations.consume_approval(
                    confirmation_id=request.confirmation_reference,
                    session_id=request.session_id,
                    expected_hwnd=win.native_handle,
                )
            except WindowConfirmationError as exc:
                return WindowActionResult(
                    request_id=request.request_id,
                    operation=WindowOperation.CLOSE,
                    app_id=win.app_id,
                    target_reference=win.window_id,
                    status=WindowActionStatus.PERMISSION_DENIED,
                    message=str(exc),
                    duration_ms=_elapsed(),
                    error_code=exc.error_code,
                )

        # Revalidate identity immediately before native API mutation
        try:
            self._revalidate(identity)
        except WindowValidationError as exc:
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=win.app_id,
                target_reference=win.window_id,
                status=WindowActionStatus.TARGET_STALE,
                message=str(exc),
                duration_ms=_elapsed(),
                error_code=exc.error_code,
            )

        if request.cancellation_token is not None and request.cancellation_token.is_set():
            return WindowActionResult(
                request_id=request.request_id,
                operation=request.operation,
                app_id=win.app_id,
                target_reference=win.window_id,
                status=WindowActionStatus.CANCELLED,
                message="Window operation cancelled before native API call.",
                duration_ms=_elapsed(),
                error_code="CANCELLED_BEFORE_EXECUTION",
            )

        # Execute approved Win32 operation
        hwnd = win.native_handle
        if request.operation == WindowOperation.FOCUS:
            if win.minimized:
                self._show_window(hwnd, SW_RESTORE)
            self._set_foreground(hwnd)
        elif request.operation == WindowOperation.MINIMIZE:
            self._show_window(hwnd, SW_MINIMIZE)
        elif request.operation == WindowOperation.MAXIMIZE:
            self._show_window(hwnd, SW_MAXIMIZE)
        elif request.operation == WindowOperation.RESTORE:
            self._show_window(hwnd, SW_RESTORE)
        elif request.operation == WindowOperation.MOVE and expected_bounds is not None:
            if win.minimized or win.maximized:
                self._show_window(hwnd, SW_RESTORE)
            self._set_pos(
                hwnd,
                expected_bounds.left,
                expected_bounds.top,
                0,
                0,
                SWP_NOSIZE | SWP_NOZORDER,
            )
        elif request.operation == WindowOperation.RESIZE and expected_bounds is not None:
            if win.minimized or win.maximized:
                self._show_window(hwnd, SW_RESTORE)
            self._set_pos(
                hwnd,
                0,
                0,
                expected_bounds.width,
                expected_bounds.height,
                SWP_NOMOVE | SWP_NOZORDER,
            )
        elif request.operation in {WindowOperation.PLACE, WindowOperation.MOVE_TO_MONITOR} and expected_bounds is not None:
            if win.minimized or win.maximized:
                self._show_window(hwnd, SW_RESTORE)
            self._set_pos(
                hwnd,
                expected_bounds.left,
                expected_bounds.top,
                expected_bounds.width,
                expected_bounds.height,
                SWP_NOZORDER,
            )
        elif request.operation == WindowOperation.CLOSE:
            self._post_close(hwnd)

        # Post-action verification
        ver = self._verifier.verify(
            request.operation,
            identity,
            expected_bounds=expected_bounds,
            expected_monitor_index=expected_mon_idx,
            timeout_seconds=request.timeout_seconds,
            poll_interval_seconds=poll_interval_ms / 1000.0,
            cancellation_token=request.cancellation_token,
        )

        duration = _elapsed()
        self._logger.info(
            "app=%s operation=%s status=%s duration_ms=%s",
            win.app_id or "unknown",
            request.operation.value,
            ver.status.value,
            duration,
        )

        msg = self._build_outcome_message(
            operation=request.operation,
            status=ver.status,
            display_name=win.app_display_name,
            language=language,
            addr=address_user_as,
        )

        return WindowActionResult(
            request_id=request.request_id,
            operation=request.operation,
            app_id=win.app_id,
            target_reference=win.window_id,
            status=ver.status,
            message=msg,
            state_before=win.state.value,
            state_after=ver.state_after,
            requested_bounds=expected_bounds.to_dict() if expected_bounds else None,
            observed_bounds=ver.observed_bounds.to_dict() if ver.observed_bounds else None,
            verification_evidence=ver.evidence,
            duration_ms=duration,
            warnings=warnings,
            side_effect_possible=True,
        )

    @staticmethod
    def _build_outcome_message(
        *,
        operation: WindowOperation,
        status: WindowActionStatus,
        display_name: str,
        language: str,
        addr: str,
    ) -> str:
        if status == WindowActionStatus.CANCELLED:
            return f"Window action verification cancelled. The requested {operation.value.lower()} operation on {display_name} may already have completed."
        if status == WindowActionStatus.WAITING_FOR_USER:
            return f"{addr.capitalize()}, close request bhej di hai, lekin {display_name} abhi bhi open hai. Please check if it is asking to save your work."
        if status == WindowActionStatus.ACTION_REQUESTED_UNVERIFIED:
            if operation == WindowOperation.FOCUS:
                return f"{addr.capitalize()}, Windows ne foreground switch allow nahi kiya. {display_name} open hai, lekin main use saamne nahi la paya."
            return f"{addr.capitalize()}, request bhej di hai, lekin main {operation.value.lower()} complete hone ki verification nahi kar paya."
        if status == WindowActionStatus.TARGET_STALE:
            return f"Target window {display_name} closed or changed before verification completed."

        if language == "hinglish":
            templates = {
                WindowOperation.FOCUS: f"Bilkul {addr}, {display_name} ab saamne hai.",
                WindowOperation.MINIMIZE: f"{addr.capitalize()}, {display_name} minimize ho gaya hai.",
                WindowOperation.MAXIMIZE: f"{display_name} maximize kar diya hai, {addr}.",
                WindowOperation.RESTORE: f"{addr.capitalize()}, {display_name} normal window size mein aa gaya hai.",
                WindowOperation.MOVE: f"{addr.capitalize()}, {display_name} ko new position par move kar diya hai.",
                WindowOperation.RESIZE: f"{addr.capitalize()}, {display_name} ka size update ho gaya hai.",
                WindowOperation.PLACE: f"Bilkul {addr}, {display_name} ko requested position par rakh diya hai.",
                WindowOperation.MOVE_TO_MONITOR: f"{addr.capitalize()}, {display_name} ko target monitor par move kar diya hai.",
                WindowOperation.CLOSE: f"{addr.capitalize()}, {display_name} window close ho gayi hai.",
            }
            return templates[operation]

        return f"{display_name} {operation.value.lower()} verified."
