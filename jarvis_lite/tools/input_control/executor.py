"""Serialized input execution coordinator with mandatory cleanup and emergency stop."""

from __future__ import annotations

import logging
import platform
import threading
import time

from jarvis_lite.tools.input_control.emergency_stop import EmergencyStopController
from jarvis_lite.tools.input_control.errors import (
    InputTargetError,
    InputValidationError,
)
from jarvis_lite.tools.input_control.input_state import InputStateTracker
from jarvis_lite.tools.input_control.keyboard import KeyboardController
from jarvis_lite.tools.input_control.models import (
    CleanupStatus,
    InputActionRequest,
    InputActionResult,
    InputActionStatus,
    InputOperation,
    InputVerificationLevel,
)
from jarvis_lite.tools.input_control.mouse import MouseController


class InputExecutor:
    """Serializes desktop input operations, enforces policies, and guarantees cleanup."""

    def __init__(
        self,
        *,
        mouse_controller: MouseController,
        keyboard_controller: KeyboardController,
        emergency_stop: EmergencyStopController,
        logger: logging.Logger | None = None,
    ) -> None:
        self._mouse = mouse_controller
        self._keyboard = keyboard_controller
        self._estop = emergency_stop
        self._logger = logger or logging.getLogger("jarvis_lite.input")
        self._lock = threading.Lock()
        self._cleanup_blocked = False

    def stop_active(self) -> InputActionResult:
        triggered = self._estop.trigger_stop()
        return InputActionResult(
            request_id="stop",
            operation=InputOperation.STOP_AUTOMATION,
            target_app_id=None,
            target_reference=None,
            status=InputActionStatus.EMERGENCY_STOPPED if triggered else InputActionStatus.SUCCESS_VERIFIED,
            verification_level=InputVerificationLevel.NOT_EXECUTED,
            cancellation_requested=triggered,
            safe_message=(
                "Automation stop kar di hai, sir. Pressed input state check/cleanup active hai."
                if triggered
                else "No desktop input operation is currently active."
            ),
        )

    def execute(
        self,
        request: InputActionRequest,
        *,
        automation_enabled: bool = True,
        keyboard_mouse_enabled: bool = True,
        input_section_enabled: bool = True,
        mouse_enabled: bool = True,
        keyboard_enabled: bool = True,
        unicode_typing_enabled: bool = True,
        require_verified_target: bool = True,
        require_foreground_for_keyboard: bool = True,
        max_text_length: int = 500,
        max_click_count: int = 5,
        max_key_repeat_count: int = 10,
        typing_delay_ms: int = 20,
        failsafe_enabled: bool = True,
        allow_cross_window_drag: bool = False,
        allow_protected_targets: bool = False,
        allow_terminal_typing: bool = False,
        arm_emergency_hotkey: bool = False,
    ) -> InputActionResult:
        start = time.perf_counter()

        def _elapsed() -> float:
            return round((time.perf_counter() - start) * 1000.0, 2)

        if request.operation == InputOperation.STOP_AUTOMATION:
            return self.stop_active()

        if self._cleanup_blocked:
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=InputActionStatus.CLEANUP_FAILED,
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                cleanup_status=CleanupStatus.CLEANUP_FAILED,
                duration_ms=_elapsed(),
                error_code="CLEANUP_BLOCKED",
                safe_message="Previous input cleanup failed; input automation is locked until manual recovery.",
            )

        if request.cancellation_token is not None and request.cancellation_token.is_set():
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=InputActionStatus.CANCELLED,
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                cancellation_requested=True,
                duration_ms=_elapsed(),
                error_code="CANCELLED_BEFORE_EXECUTION",
                safe_message="Input operation cancelled before execution.",
            )

        if platform.system() != "Windows":
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=InputActionStatus.UNSUPPORTED_OPERATION,
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                duration_ms=_elapsed(),
                error_code="UNSUPPORTED_PLATFORM",
                safe_message="Desktop input automation is only supported on Windows.",
            )

        if not (automation_enabled and keyboard_mouse_enabled and input_section_enabled):
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=InputActionStatus.DISABLED,
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                duration_ms=_elapsed(),
                error_code="INPUT_CONTROL_DISABLED",
                safe_message="Keyboard and mouse automation is disabled in configuration.",
            )

        is_mouse = request.operation in {
            InputOperation.MOUSE_POSITION,
            InputOperation.MOUSE_MOVE,
            InputOperation.MOUSE_MOVE_RELATIVE,
            InputOperation.MOUSE_CLICK,
            InputOperation.MOUSE_DOUBLE_CLICK,
            InputOperation.MOUSE_SCROLL,
            InputOperation.MOUSE_DRAG,
        }
        if is_mouse and not mouse_enabled:
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=InputActionStatus.DISABLED,
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                duration_ms=_elapsed(),
                error_code="MOUSE_DISABLED",
                safe_message="Mouse control is disabled in configuration.",
            )
        if not is_mouse and not keyboard_enabled:
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=InputActionStatus.DISABLED,
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                duration_ms=_elapsed(),
                error_code="KEYBOARD_DISABLED",
                safe_message="Keyboard control is disabled in configuration.",
            )

        if not self._lock.acquire(blocking=False):
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=InputActionStatus.FAILED,
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                duration_ms=_elapsed(),
                error_code="INPUT_LOCK_BUSY",
                safe_message="Sir, ek desktop input operation already active hai.",
            )

        state = InputStateTracker(
            active_operation_id=request.request_id,
            active_target=request.target,
        )
        token = request.cancellation_token or threading.Event()
        req_with_token = InputActionRequest(
            operation=request.operation,
            target=request.target,
            coordinate_space=request.coordinate_space,
            arguments=request.arguments,
            duration_seconds=request.duration_seconds,
            timeout_seconds=request.timeout_seconds,
            dry_run=request.dry_run,
            request_id=request.request_id,
            session_id=request.session_id,
            input_source=request.input_source,
            cancellation_token=token,
        )

        armed_hotkey = False
        warnings: list[str] = []
        try:
            if arm_emergency_hotkey and not request.dry_run and request.operation != InputOperation.MOUSE_POSITION:
                ok_arm, arm_err = self._estop.arm(token)
                if ok_arm:
                    armed_hotkey = True
                elif arm_err:
                    warnings.append(f"Emergency hotkey unavailable: {arm_err}")

            if is_mouse:
                res = self._mouse.execute(
                    req_with_token,
                    state,
                    max_click_count=max_click_count,
                    failsafe_enabled=failsafe_enabled,
                    allow_cross_window_drag=allow_cross_window_drag,
                )
            else:
                res = self._keyboard.execute(
                    req_with_token,
                    state,
                    require_verified_target=require_verified_target,
                    require_foreground=require_foreground_for_keyboard,
                    allow_protected=allow_protected_targets,
                    allow_terminal=allow_terminal_typing,
                    max_text_length=max_text_length,
                    max_key_repeat_count=max_key_repeat_count,
                    typing_delay_ms=typing_delay_ms,
                    unicode_enabled=unicode_typing_enabled,
                )
        except InputValidationError as exc:
            res = InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=InputActionStatus.INVALID_ARGUMENT,
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                error_code=exc.error_code,
                safe_message=str(exc),
            )
        except InputTargetError as exc:
            status_map = {
                "TARGET_NOT_FOUND": InputActionStatus.TARGET_NOT_FOUND,
                "TARGET_AMBIGUOUS": InputActionStatus.TARGET_AMBIGUOUS,
                "TARGET_CHANGED": InputActionStatus.TARGET_CHANGED,
                "TARGET_NOT_FOREGROUND": InputActionStatus.TARGET_RESTRICTED,
                "TARGET_RESTRICTED": InputActionStatus.TARGET_RESTRICTED,
                "TERMINAL_TARGET_RESTRICTED": InputActionStatus.TARGET_RESTRICTED,
                "TARGET_COVERED": InputActionStatus.TARGET_RESTRICTED,
                "CROSS_WINDOW_DRAG_FORBIDDEN": InputActionStatus.TARGET_RESTRICTED,
            }
            res = InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=None,
                target_reference=request.target,
                status=status_map.get(exc.error_code, InputActionStatus.TARGET_RESTRICTED),
                verification_level=InputVerificationLevel.NOT_EXECUTED,
                error_code=exc.error_code,
                safe_message=str(exc),
            )
        finally:
            cleanup_status = state.cleanup()
            if cleanup_status == CleanupStatus.CLEANUP_FAILED:
                self._cleanup_blocked = True
            if armed_hotkey:
                self._estop.disarm()
            self._lock.release()

        final_warnings = list(res.warnings) + warnings
        final_status = (
            InputActionStatus.CLEANUP_FAILED
            if cleanup_status == CleanupStatus.CLEANUP_FAILED
            else res.status
        )
        duration = _elapsed()
        self._logger.info(
            "operation=%s app=%s status=%s events=%s duration_ms=%s",
            request.operation.value,
            res.target_app_id or "desktop",
            final_status.value,
            res.submitted_event_count,
            duration,
        )

        return InputActionResult(
            request_id=res.request_id,
            operation=res.operation,
            target_app_id=res.target_app_id,
            target_reference=res.target_reference,
            status=final_status,
            verification_level=res.verification_level,
            safe_message=res.safe_message,
            requested_event_count=res.requested_event_count,
            submitted_event_count=res.submitted_event_count,
            completed_units=res.completed_units,
            requested_coordinates=res.requested_coordinates,
            observed_coordinates=res.observed_coordinates,
            duration_ms=duration,
            cancellation_requested=res.cancellation_requested or token.is_set(),
            cleanup_status=cleanup_status,
            side_effect_possible=res.side_effect_possible,
            warnings=final_warnings,
            error_code="CLEANUP_FAILED" if cleanup_status == CleanupStatus.CLEANUP_FAILED else res.error_code,
        )
