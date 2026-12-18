"""Display brightness inspection and bounded brightness control (WMI / DXVA2)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from jarvis_lite.tools.system_control.errors import SystemValidationError
from jarvis_lite.tools.system_control.models import (
    DisplayBackendType,
    DisplayBrightnessInfo,
    SystemControlOperation,
    SystemControlRequest,
    SystemControlResult,
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.system_control.validation import (
    nearest_supported_brightness_level,
    validate_brightness_percent,
    validate_step_percent,
)
from jarvis_lite.tools.system_control.verification import verify_percentage_readback
from jarvis_lite.tools.windows_native.display_backend import (
    DisplayBackendProtocol,
    RawDisplayBrightness,
)


def _to_display_info(raw: RawDisplayBrightness) -> DisplayBrightnessInfo:
    try:
        bk = DisplayBackendType(raw.backend)
    except ValueError:
        bk = DisplayBackendType.UNSUPPORTED
    return DisplayBrightnessInfo(
        display_reference=raw.display_id,
        display_name=raw.display_name,
        backend=bk,
        supported=raw.supported,
        current_brightness_percent=raw.current_percent,
        supported_levels=raw.supported_levels,
        minimum_value=raw.min_value,
        maximum_value=raw.max_value,
        monitor_reference=raw.display_id,
        warnings=raw.warnings,
    )


class BrightnessController:
    """Bounded display brightness controller with hardware-capability honesty."""

    def __init__(
        self,
        backend: DisplayBackendProtocol,
        *,
        clock_fn: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        self._backend = backend
        self._clock = clock_fn
        self._logger = logger or logging.getLogger("jarvis_lite.tools.display")

    def execute(
        self,
        request: SystemControlRequest,
        *,
        automation_enabled: bool = True,
        system_controls_enabled: bool = True,
        display_enabled: bool = True,
        preferred_backend: str = "auto",
        default_step_percent: int = 10,
        min_brightness_percent: int = 10,
        max_brightness_percent: int = 100,
        verify_after_write: bool = True,
    ) -> SystemControlResult:
        t0 = self._clock()

        def _ms() -> float:
            return round((self._clock() - t0) * 1000.0, 2)

        if request.cancellation_token is not None and request.cancellation_token.is_set():
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.CANCELLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="CANCELLED",
                safe_message="Display brightness operation cancelled before execution.",
            )

        if not (automation_enabled and system_controls_enabled and display_enabled):
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.FEATURE_DISABLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="FEATURE_DISABLED",
                safe_message="Display brightness control is disabled in configuration.",
            )

        try:
            displays = [_to_display_info(d) for d in self._backend.list_displays(preferred_backend=preferred_backend)]
        except Exception as exc:  # noqa: BLE001
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="DISPLAY_QUERY_FAILED",
                safe_message=f"Display query failed: {exc}",
            )

        if request.operation == SystemControlOperation.DISPLAY_LIST:
            supported_cnt = sum(1 for d in displays if d.supported)
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=displays[0].display_reference if displays else None,
                status=SystemControlStatus.SUCCESS_VERIFIED,
                verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                duration_ms=_ms(),
                details={
                    "displays": [d.to_dict() for d in displays],
                    "supported_count": supported_cnt,
                    "total_count": len(displays),
                },
                safe_message=f"Displays discovered: {len(displays)} ({supported_cnt} brightness-capable).",
            )

        if not displays:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="UNSUPPORTED_BRIGHTNESS",
                safe_message="Sir, is monitor mein Windows ke through brightness control available nahi hai.",
            )

        # Target resolution
        target_disp: DisplayBrightnessInfo | None = None
        if request.target_device:
            needle = request.target_device.strip().lower()
            for d in displays:
                if d.display_reference.lower() == needle or needle in d.display_name.lower():
                    target_disp = d
                    break
            if target_disp is None:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=request.target_device,
                    status=SystemControlStatus.DEVICE_NOT_FOUND,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="DISPLAY_NOT_FOUND",
                    safe_message=f"Display '{request.target_device}' not found.",
                )
        else:
            capable = [d for d in displays if d.supported]
            if len(capable) > 1:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=None,
                    status=SystemControlStatus.INVALID_ARGUMENT,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="AMBIGUOUS_DISPLAY",
                    safe_message="Multiple brightness-capable displays found; specify one such as D1 or D2.",
                )
            target_disp = capable[0] if capable else displays[0]

        if not target_disp.supported or target_disp.current_brightness_percent is None:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=target_disp.display_reference,
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="UNSUPPORTED_BRIGHTNESS",
                safe_message="Sir, is display ka brightness control Windows API ke through available nahi hai.",
            )

        before_pct = target_disp.current_brightness_percent
        if request.operation == SystemControlOperation.DISPLAY_GET_BRIGHTNESS:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=target_disp.display_reference,
                status=SystemControlStatus.SUCCESS_VERIFIED,
                verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                observed_value_before=before_pct,
                observed_value_after=before_pct,
                duration_ms=_ms(),
                details={"display": target_disp.to_dict()},
                safe_message=f"Sir, current screen brightness {before_pct} percent hai ({target_disp.display_reference}).",
            )

        warnings_list: list[str] = []
        try:
            if request.operation == SystemControlOperation.DISPLAY_SET_BRIGHTNESS:
                requested_pct = validate_brightness_percent(
                    request.arguments.get("percent"),
                    min_percent=min_brightness_percent,
                    max_percent=max_brightness_percent,
                )
            elif request.operation == SystemControlOperation.DISPLAY_INCREASE_BRIGHTNESS:
                step = int(round(float(validate_step_percent(request.arguments.get("step"), default_step=default_step_percent))))
                clamped = min(max_brightness_percent, before_pct + step)
                if clamped != before_pct + step:
                    warnings_list.append(f"Clamped brightness to maximum safe limit {max_brightness_percent}%.")
                requested_pct = validate_brightness_percent(clamped, min_percent=min_brightness_percent, max_percent=max_brightness_percent)
            elif request.operation == SystemControlOperation.DISPLAY_DECREASE_BRIGHTNESS:
                step = int(round(float(validate_step_percent(request.arguments.get("step"), default_step=default_step_percent))))
                clamped = max(min_brightness_percent, before_pct - step)
                if clamped != before_pct - step:
                    warnings_list.append(f"Clamped brightness to minimum safe visibility limit {min_brightness_percent}%.")
                requested_pct = validate_brightness_percent(clamped, min_percent=min_brightness_percent, max_percent=max_brightness_percent)
            else:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=target_disp.display_reference,
                    status=SystemControlStatus.UNSUPPORTED_OPERATION,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="UNSUPPORTED_OPERATION",
                    safe_message=f"Unsupported display operation '{request.operation}'.",
                )
        except SystemValidationError as exc:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=target_disp.display_reference,
                status=SystemControlStatus.INVALID_ARGUMENT,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code=exc.error_code,
                safe_message=str(exc),
            )

        target_pct = nearest_supported_brightness_level(
            requested_pct,
            target_disp.supported_levels,
            min_percent=min_brightness_percent,
            max_percent=max_brightness_percent,
        )
        if target_pct != requested_pct:
            warnings_list.append(f"Snapped requested {requested_pct}% to nearest supported level {target_pct}%.")

        if request.dry_run:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=target_disp.display_reference,
                status=SystemControlStatus.DRY_RUN_COMPLETED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                warnings=warnings_list,
                duration_ms=_ms(),
                safe_message=f"Dry-run: brightness change {before_pct}% -> {target_pct}% on {target_disp.display_reference} validated.",
            )

        if target_pct == before_pct:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=target_disp.display_reference,
                status=SystemControlStatus.ALREADY_IN_REQUESTED_STATE,
                verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                observed_value_after=before_pct,
                warnings=warnings_list,
                duration_ms=_ms(),
                safe_message=f"Sir, brightness pehle se {before_pct} percent par hai.",
            )

        try:
            after_raw = self._backend.set_brightness(
                target_disp.display_reference, target_pct, preferred_backend=preferred_backend
            )
        except Exception as exc:  # noqa: BLE001
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=target_disp.display_reference,
                status=SystemControlStatus.FAILED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                duration_ms=_ms(),
                error_code="BRIGHTNESS_WRITE_FAILED",
                safe_message=f"Failed to change display brightness: {exc}",
            )

        if not verify_after_write or after_raw.current_percent is None:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=target_disp.display_reference,
                status=SystemControlStatus.ACTION_REQUESTED_UNVERIFIED,
                verification_level=SystemVerificationLevel.REQUEST_ACCEPTED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                side_effect_possible=True,
                duration_ms=_ms(),
                safe_message="Brightness request submitted, but read-back state was unavailable.",
            )

        st, v_lvl, note = verify_percentage_readback(requested_pct, after_raw.current_percent, tolerance_percent=2.0)
        if note:
            warnings_list.append(note)
        self._logger.info(
            "operation=%s requested=%s observed=%s status=%s",
            request.operation.value,
            requested_pct,
            after_raw.current_percent,
            st.value,
        )
        return SystemControlResult(
            request_id=request.request_id,
            operation=request.operation,
            target_reference=target_disp.display_reference,
            status=st,
            verification_level=v_lvl,
            requested_value=requested_pct,
            observed_value_before=before_pct,
            observed_value_after=after_raw.current_percent,
            side_effect_possible=True,
            warnings=warnings_list,
            duration_ms=_ms(),
            safe_message=(
                f"Screen brightness {after_raw.current_percent} percent kar diya hai."
                if st in {SystemControlStatus.SUCCESS_VERIFIED, SystemControlStatus.ADJUSTED_VALUE_VERIFIED}
                else f"Brightness request sent ({requested_pct}%), observed {after_raw.current_percent}% (unverified)."
            ),
        )
