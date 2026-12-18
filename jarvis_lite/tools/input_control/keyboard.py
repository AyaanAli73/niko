"""Bounded, target-guarded Win32 keyboard and multilingual Unicode typing operations."""

from __future__ import annotations

import time
from collections.abc import Callable

from jarvis_lite.tools.input_control.emergency_stop import EmergencyStopController
from jarvis_lite.tools.input_control.errors import InputValidationError
from jarvis_lite.tools.input_control.input_state import InputStateTracker
from jarvis_lite.tools.input_control.models import (
    InputActionRequest,
    InputActionResult,
    InputActionStatus,
    InputOperation,
    InputVerificationLevel,
)
from jarvis_lite.tools.input_control.shortcuts import (
    VK_CONTROL,
    VK_MENU,
    VK_SHIFT,
    resolve_approved_shortcut,
    resolve_single_key,
)
from jarvis_lite.tools.input_control.target_guard import InputTargetGuard
from jarvis_lite.tools.input_control.unicode_input import validate_and_encode_text
from jarvis_lite.tools.window_management.models import WindowInfo
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.windows_native.input_api import SendInputOutcome, win32_input_api


class KeyboardController:
    """Executes validated key presses, approved shortcuts, and Unicode text batching."""

    def __init__(
        self,
        *,
        monitors: MonitorDiscoveryService,
        target_guard: InputTargetGuard,
        emergency_stop: EmergencyStopController,
        send_vk_fn: Callable[[list[tuple[int, bool, bool]]], SendInputOutcome] | None = None,
        send_unicode_fn: Callable[[list[int]], SendInputOutcome] | None = None,
        is_phys_pressed_fn: Callable[[int], bool] | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._monitors = monitors
        self._guard = target_guard
        self._estop = emergency_stop
        self._send_vk = send_vk_fn or (lambda *a, **kw: win32_input_api.send_vk_events(*a, **kw))
        self._send_unicode = send_unicode_fn or (
            lambda *a, **kw: win32_input_api.send_unicode_units(*a, **kw)
        )
        self._is_phys_pressed = is_phys_pressed_fn or (
            lambda *a, **kw: win32_input_api.is_key_pressed_physically(*a, **kw)
        )
        self._clock = clock_fn
        self._sleep = sleep_fn

    def execute(
        self,
        request: InputActionRequest,
        state: InputStateTracker,
        *,
        require_verified_target: bool = True,
        require_foreground: bool = True,
        allow_protected: bool = False,
        allow_terminal: bool = False,
        max_text_length: int = 500,
        max_key_repeat_count: int = 10,
        typing_delay_ms: int = 20,
        unicode_enabled: bool = True,
    ) -> InputActionResult:
        token = request.cancellation_token
        deadline = self._clock() + max(0.5, request.timeout_seconds)
        monitors = self._monitors.list_monitors()

        if not request.target:
            raise InputValidationError(
                "Keyboard operations require an explicit verified target application or window.",
                "MISSING_TARGET",
            )

        # Resolve and validate target (in dry-run we validate identity without requiring foreground focus mutation)
        target_win: WindowInfo = self._guard.validate_named_target(
            request.target,
            require_foreground=(False if request.dry_run else require_foreground),
            allow_protected=allow_protected,
            allow_terminal=allow_terminal,
            require_verified_identity=require_verified_target,
        )

        if request.operation in {InputOperation.KEY_PRESS, InputOperation.KEY_REPEAT}:
            key_name = str(request.arguments.get("key", ""))
            spec = resolve_single_key(key_name)
            count = int(request.arguments.get("count", 1))
            if count < 1 or count > max_key_repeat_count:
                raise InputValidationError(
                    f"Key repeat count ({count}) must be between 1 and {max_key_repeat_count}.",
                    "INVALID_REPEAT_COUNT",
                )

            if request.dry_run:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=target_win.app_id,
                    target_reference=target_win.window_id,
                    status=InputActionStatus.DRY_RUN_COMPLETED,
                    verification_level=InputVerificationLevel.NOT_EXECUTED,
                    safe_message=f"Dry-run: key '{spec.canonical}' ({count}x) in {target_win.app_display_name} validated.",
                )

            submitted = 0
            completed = 0
            for i in range(count):
                if (token is not None and token.is_set()) or self._estop.check_corner_failsafe(monitors, token):
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id,
                        target_reference=target_win.window_id,
                        status=InputActionStatus.CANCELLED,
                        verification_level=InputVerificationLevel.PARTIALLY_EXECUTED if completed else InputVerificationLevel.NOT_EXECUTED,
                        requested_event_count=count * 2,
                        submitted_event_count=submitted,
                        completed_units=completed,
                        cancellation_requested=True,
                        side_effect_possible=completed > 0,
                        safe_message="Key press sequence cancelled.",
                    )
                if self._clock() > deadline:
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id,
                        target_reference=target_win.window_id,
                        status=InputActionStatus.TIMEOUT,
                        verification_level=InputVerificationLevel.PARTIALLY_EXECUTED if completed else InputVerificationLevel.NOT_EXECUTED,
                        requested_event_count=count * 2,
                        submitted_event_count=submitted,
                        completed_units=completed,
                        error_code="TIMEOUT",
                        safe_message="Key press timed out.",
                    )
                if i > 0 and require_foreground:
                    self._guard.verify_still_foreground(target_win)

                state.record_key_down(spec.vk, spec.extended)
                out_down = self._send_vk([(spec.vk, False, spec.extended)])
                submitted += out_down.submitted
                if not out_down.success:
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id,
                        target_reference=target_win.window_id,
                        status=InputActionStatus.FAILED,
                        verification_level=InputVerificationLevel.PARTIALLY_EXECUTED if completed else InputVerificationLevel.NOT_EXECUTED,
                        requested_event_count=count * 2,
                        submitted_event_count=submitted,
                        completed_units=completed,
                        error_code="SEND_INPUT_FAILED",
                        safe_message="Failed to submit native key down event.",
                    )
                out_up = self._send_vk([(spec.vk, True, spec.extended)])
                submitted += out_up.submitted
                if out_up.success:
                    state.record_key_up(spec.vk, spec.extended)
                    completed += 1
                if i < count - 1:
                    self._sleep(0.03)

            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=target_win.app_id,
                target_reference=target_win.window_id,
                status=InputActionStatus.INPUT_SUBMITTED,
                verification_level=InputVerificationLevel.INPUT_SUBMITTED,
                requested_event_count=count * 2,
                submitted_event_count=submitted,
                completed_units=completed,
                side_effect_possible=True,
                safe_message=f"Key '{spec.canonical}' ({completed}x) submitted to {target_win.app_display_name}.",
            )

        if request.operation == InputOperation.KEY_SHORTCUT:
            shortcut_str = str(request.arguments.get("shortcut", ""))
            norm, mod_vks, key_spec = resolve_approved_shortcut(shortcut_str)

            if request.dry_run:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=target_win.app_id,
                    target_reference=target_win.window_id,
                    status=InputActionStatus.DRY_RUN_COMPLETED,
                    verification_level=InputVerificationLevel.NOT_EXECUTED,
                    safe_message=f"Dry-run: approved shortcut '{norm}' for {target_win.app_display_name} validated.",
                )

            # Check conflicting physical modifiers held by the user
            for check_vk in (VK_CONTROL, VK_SHIFT, VK_MENU):
                if check_vk not in mod_vks and self._is_phys_pressed(check_vk):
                    raise InputValidationError(
                        "Conflicting physical modifier key is currently held; release modifiers and retry.",
                        "MODIFIER_CONFLICT",
                    )

            submitted = 0
            req_events = (len(mod_vks) * 2) + 2
            # Press owned modifiers
            for mvk in mod_vks:
                state.record_key_down(mvk, False)
                out = self._send_vk([(mvk, False, False)])
                submitted += out.submitted
                if not out.success:
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id,
                        target_reference=target_win.window_id,
                        status=InputActionStatus.FAILED,
                        verification_level=InputVerificationLevel.NOT_EXECUTED,
                        requested_event_count=req_events,
                        submitted_event_count=submitted,
                        error_code="SEND_INPUT_FAILED",
                        safe_message="Shortcut modifier press failed.",
                    )

            # Press & release primary key
            state.record_key_down(key_spec.vk, key_spec.extended)
            out_kd = self._send_vk([(key_spec.vk, False, key_spec.extended)])
            submitted += out_kd.submitted
            out_ku = self._send_vk([(key_spec.vk, True, key_spec.extended)])
            submitted += out_ku.submitted
            if out_ku.success:
                state.record_key_up(key_spec.vk, key_spec.extended)

            # Release owned modifiers in reverse order
            for mvk in reversed(mod_vks):
                out_mu = self._send_vk([(mvk, True, False)])
                submitted += out_mu.submitted
                if out_mu.success:
                    state.record_key_up(mvk, False)

            ok = out_kd.success and out_ku.success and (submitted == req_events)
            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=target_win.app_id,
                target_reference=target_win.window_id,
                status=InputActionStatus.INPUT_SUBMITTED if ok else InputActionStatus.PARTIAL_EXECUTION,
                verification_level=InputVerificationLevel.INPUT_SUBMITTED,
                requested_event_count=req_events,
                submitted_event_count=submitted,
                completed_units=1 if ok else 0,
                side_effect_possible=True,
                safe_message=f"Shortcut '{norm}' submitted to {target_win.app_display_name}.",
            )

        if request.operation == InputOperation.TYPE_TEXT:
            if not unicode_enabled:
                raise InputValidationError("Unicode typing is disabled in configuration.", "DISABLED")
            raw_text = str(request.arguments.get("text", ""))
            payload = validate_and_encode_text(raw_text, max_length=max_text_length)

            if request.dry_run:
                return InputActionResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_app_id=target_win.app_id,
                    target_reference=target_win.window_id,
                    status=InputActionStatus.DRY_RUN_COMPLETED,
                    verification_level=InputVerificationLevel.NOT_EXECUTED,
                    requested_event_count=payload.native_event_count,
                    safe_message=(
                        f"Dry-run: {payload.code_point_count} characters ({payload.utf16_unit_count} UTF-16 units) "
                        f"validated for {target_win.app_display_name}. No text typed."
                    ),
                )

            batch_size = 16
            units = payload.utf16_units
            submitted = 0
            completed_units = 0
            delay_sec = max(0.0, typing_delay_ms / 1000.0)

            for offset in range(0, len(units), batch_size):
                if (token is not None and token.is_set()) or self._estop.check_corner_failsafe(monitors, token):
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id,
                        target_reference=target_win.window_id,
                        status=InputActionStatus.CANCELLED,
                        verification_level=InputVerificationLevel.PARTIALLY_EXECUTED if completed_units else InputVerificationLevel.NOT_EXECUTED,
                        requested_event_count=payload.native_event_count,
                        submitted_event_count=submitted,
                        completed_units=completed_units,
                        cancellation_requested=True,
                        side_effect_possible=completed_units > 0,
                        safe_message=f"Typing cancelled after {completed_units} of {payload.utf16_unit_count} UTF-16 units.",
                    )
                if self._clock() > deadline:
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id,
                        target_reference=target_win.window_id,
                        status=InputActionStatus.TIMEOUT,
                        verification_level=InputVerificationLevel.PARTIALLY_EXECUTED if completed_units else InputVerificationLevel.NOT_EXECUTED,
                        requested_event_count=payload.native_event_count,
                        submitted_event_count=submitted,
                        completed_units=completed_units,
                        error_code="TIMEOUT",
                        side_effect_possible=completed_units > 0,
                        safe_message="Text typing timed out.",
                    )

                if offset > 0 and require_foreground:
                    self._guard.verify_still_foreground(target_win)

                chunk = units[offset : offset + batch_size]
                out = self._send_unicode(chunk)
                submitted += out.submitted
                if not out.success:
                    return InputActionResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_app_id=target_win.app_id,
                        target_reference=target_win.window_id,
                        status=InputActionStatus.PARTIAL_EXECUTION if completed_units else InputActionStatus.FAILED,
                        verification_level=InputVerificationLevel.PARTIALLY_EXECUTED if completed_units else InputVerificationLevel.UNVERIFIED,
                        requested_event_count=payload.native_event_count,
                        submitted_event_count=submitted,
                        completed_units=completed_units,
                        error_code="SEND_INPUT_PARTIAL_OR_FAILED",
                        side_effect_possible=submitted > 0,
                        safe_message="Native text input submission failed or was blocked by Windows.",
                    )
                completed_units += len(chunk)
                if offset + batch_size < len(units) and delay_sec > 0:
                    self._sleep(delay_sec)

            return InputActionResult(
                request_id=request.request_id,
                operation=request.operation,
                target_app_id=target_win.app_id,
                target_reference=target_win.window_id,
                status=InputActionStatus.INPUT_SUBMITTED,
                verification_level=InputVerificationLevel.INPUT_SUBMITTED,
                requested_event_count=payload.native_event_count,
                submitted_event_count=submitted,
                completed_units=completed_units,
                side_effect_possible=True,
                safe_message=(
                    f"Sir, {target_win.app_display_name} mein text input ({payload.code_point_count} chars) bhej diya hai."
                ),
            )

        raise InputValidationError(f"Unsupported keyboard operation: {request.operation}", "UNSUPPORTED_OPERATION")
