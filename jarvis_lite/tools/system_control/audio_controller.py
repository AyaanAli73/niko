"""Master audio endpoint controller with mandatory read-back, locking, and high-volume confirmation."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from jarvis_lite.tools.system_control.audio_devices import AudioDeviceService
from jarvis_lite.tools.system_control.errors import (
    SystemConfirmationError,
    SystemControlError,
    SystemDeviceError,
    SystemValidationError,
)
from jarvis_lite.tools.system_control.models import (
    AudioEndpointInfo,
    AudioEndpointState,
    SystemControlOperation,
    SystemControlRequest,
    SystemControlResult,
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.system_control.validation import (
    validate_step_percent,
    validate_volume_percent,
)
from jarvis_lite.tools.system_control.verification import (
    percent_to_scalar,
    scalar_to_percent,
    verify_mute_readback,
    verify_percentage_readback,
)
from jarvis_lite.tools.windows_native.audio_backend import AudioBackendProtocol


@dataclass
class PendingAudioConfirmation:
    confirmation_id: str
    session_id: str
    operation: SystemControlOperation
    target_percent: int | float | None
    endpoint_reference: str
    created_monotonic: float
    expires_monotonic: float
    consumed: bool = False
    rejected: bool = False


class AudioConfirmationManager:
    """Single-use, session-bound confirmation for high-volume transitions."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 30.0,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = max(5.0, ttl_seconds)
        self._clock = clock_fn
        self._pending: dict[str, PendingAudioConfirmation] = {}
        self._latest_id: str | None = None

    def create(
        self,
        *,
        session_id: str,
        operation: SystemControlOperation,
        target_percent: int | float | None,
        endpoint_reference: str,
    ) -> PendingAudioConfirmation:
        now = self._clock()
        cid = str(uuid.uuid4())
        entry = PendingAudioConfirmation(
            confirmation_id=cid,
            session_id=session_id,
            operation=operation,
            target_percent=target_percent,
            endpoint_reference=endpoint_reference,
            created_monotonic=now,
            expires_monotonic=now + self._ttl,
        )
        self._pending[cid] = entry
        self._latest_id = cid
        return entry

    def get_active(self, session_id: str = "") -> PendingAudioConfirmation | None:
        if not self._latest_id:
            return None
        entry = self._pending.get(self._latest_id)
        if entry is None or entry.consumed or entry.rejected:
            return None
        if session_id and entry.session_id and entry.session_id != session_id:
            return None
        if self._clock() > entry.expires_monotonic:
            return None
        return entry

    def consume(
        self,
        *,
        confirmation_id: str,
        session_id: str,
        expected_operation: SystemControlOperation,
        expected_endpoint_reference: str,
    ) -> PendingAudioConfirmation:
        entry = self._pending.get(confirmation_id)
        if entry is None:
            raise SystemConfirmationError("Audio confirmation ID not found.", "MISSING_CONFIRMATION")
        if entry.consumed:
            raise SystemConfirmationError("Audio confirmation has already been used.", "CONFIRMATION_REUSED")
        if entry.rejected:
            raise SystemConfirmationError("Audio confirmation was cancelled by the user.", "CONFIRMATION_REJECTED")
        if entry.session_id and session_id and entry.session_id != session_id:
            raise SystemConfirmationError("Confirmation belongs to another session.", "CONFIRMATION_SESSION_MISMATCH")
        if self._clock() > entry.expires_monotonic:
            raise SystemConfirmationError("Audio confirmation expired; please request again.", "CONFIRMATION_EXPIRED")
        if entry.operation != expected_operation or entry.endpoint_reference != expected_endpoint_reference:
            raise SystemConfirmationError("Confirmation does not match the current audio request.", "CONFIRMATION_MISMATCH")
        entry.consumed = True
        return entry


class AudioController:
    """Serialized, read-back-verified Core Audio endpoint volume & mute controller."""

    def __init__(
        self,
        backend: AudioBackendProtocol,
        *,
        confirmations: AudioConfirmationManager | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        self._backend = backend
        self._devices = AudioDeviceService(backend)
        self._confirmations = confirmations or AudioConfirmationManager(clock_fn=clock_fn)
        self._clock = clock_fn
        self._logger = logger or logging.getLogger("jarvis_lite.tools.audio")
        self._lock = threading.Lock()

    @property
    def confirmations(self) -> AudioConfirmationManager:
        return self._confirmations

    def _classify_backend_error(self, exc: Exception) -> tuple[SystemControlStatus, str]:
        msg = str(exc)
        if "ENDPOINT_CHANGED" in msg:
            return SystemControlStatus.TARGET_CHANGED, "ENDPOINT_CHANGED"
        if "NO_PLAYBACK_DEVICE" in msg:
            return SystemControlStatus.DEVICE_NOT_FOUND, "NO_PLAYBACK_DEVICE"
        if "ENDPOINT_UNAVAILABLE" in msg:
            return SystemControlStatus.DEVICE_UNAVAILABLE, "ENDPOINT_UNAVAILABLE"
        if "COM" in msg.upper():
            return SystemControlStatus.DEVICE_UNAVAILABLE, "COM_ERROR"
        return SystemControlStatus.FAILED, "AUDIO_BACKEND_ERROR"

    def execute(
        self,
        request: SystemControlRequest,
        *,
        automation_enabled: bool = True,
        system_controls_enabled: bool = True,
        audio_enabled: bool = True,
        endpoint_role: str = "multimedia",
        default_step_percent: int = 10,
        min_volume_percent: int = 0,
        max_volume_percent: int = 100,
        high_volume_confirmation_enabled: bool = True,
        high_volume_threshold_percent: int = 80,
        verify_after_write: bool = True,
        verification_tolerance_percent: float = 1.0,
    ) -> SystemControlResult:
        t0 = self._clock()

        def _ms() -> float:
            return round((self._clock() - t0) * 1000.0, 2)

        token = request.cancellation_token
        if token is not None and token.is_set():
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.CANCELLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="CANCELLED",
                safe_message="Audio operation cancelled before execution.",
            )

        if not (automation_enabled and system_controls_enabled and audio_enabled):
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.FEATURE_DISABLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="FEATURE_DISABLED",
                safe_message="System audio controls are disabled in configuration.",
            )

        try:
            avail = self._backend.is_available()
        except Exception as exc:  # noqa: BLE001
            avail = False
            self._logger.error("operation=%s status=DEVICE_UNAVAILABLE err=%s", request.operation.value, type(exc).__name__)
        if not avail:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.DEVICE_UNAVAILABLE,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="AUDIO_BACKEND_UNAVAILABLE",
                safe_message="Windows Core Audio (Pycaw) backend is unavailable on this system.",
            )

        # Read-only device listing does not need mutation lock
        if request.operation == SystemControlOperation.AUDIO_LIST_DEVICES:
            try:
                devices = self._devices.list_playback_devices(role=endpoint_role)
            except Exception as exc:  # noqa: BLE001
                st, code = self._classify_backend_error(exc)
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=None,
                    status=st,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code=code,
                    safe_message=f"Audio device inspection failed: {exc}",
                )
            active = [d for d in devices if d.state == AudioEndpointState.ACTIVE]
            def_ep = next((d for d in devices if d.is_default), None)
            msg = (
                f"Playback devices: {len(active)} active ({len(devices)} total discovered). "
                + (f"Default: {def_ep.display_name}." if def_ep else "No active default device.")
            )
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=def_ep.display_name if def_ep else None,
                status=SystemControlStatus.SUCCESS_VERIFIED,
                verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                duration_ms=_ms(),
                details={
                    "default_device": def_ep.to_dict() if def_ep else None,
                    "devices": [d.to_dict() for d in devices],
                    "active_count": len(active),
                    "total_count": len(devices),
                },
                safe_message=msg,
            )

        timeout_s = max(0.2, min(15.0, float(request.timeout_seconds)))
        if not self._lock.acquire(timeout=min(2.0, timeout_s)):
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.TIMEOUT,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="AUDIO_LOCK_TIMEOUT",
                safe_message="Audio controller is busy with another operation; please retry.",
            )

        try:
            return self._execute_locked(
                request,
                t0=t0,
                endpoint_role=endpoint_role,
                default_step_percent=default_step_percent,
                min_volume_percent=min_volume_percent,
                max_volume_percent=max_volume_percent,
                high_volume_confirmation_enabled=high_volume_confirmation_enabled,
                high_volume_threshold_percent=high_volume_threshold_percent,
                verify_after_write=verify_after_write,
                verification_tolerance_percent=verification_tolerance_percent,
            )
        except SystemValidationError as exc:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.INVALID_ARGUMENT,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code=exc.error_code,
                safe_message=str(exc),
            )
        except SystemDeviceError as exc:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.DEVICE_NOT_FOUND,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code=exc.error_code,
                safe_message=str(exc),
            )
        except SystemConfirmationError as exc:
            st = (
                SystemControlStatus.CONFIRMATION_EXPIRED
                if exc.error_code == "CONFIRMATION_EXPIRED"
                else SystemControlStatus.PERMISSION_DENIED
            )
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=st,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                confirmation_required=True,
                duration_ms=_ms(),
                error_code=exc.error_code,
                safe_message=str(exc),
            )
        except SystemControlError as exc:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.FAILED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code=exc.error_code,
                safe_message=str(exc),
            )
        finally:
            self._lock.release()

    def _execute_locked(
        self,
        request: SystemControlRequest,
        *,
        t0: float,
        endpoint_role: str,
        default_step_percent: int,
        min_volume_percent: int,
        max_volume_percent: int,
        high_volume_confirmation_enabled: bool,
        high_volume_threshold_percent: int,
        verify_after_write: bool,
        verification_tolerance_percent: float,
    ) -> SystemControlResult:
        def _ms() -> float:
            return round((self._clock() - t0) * 1000.0, 2)

        token = request.cancellation_token
        try:
            endpoint: AudioEndpointInfo | None = self._devices.get_default_endpoint(role=endpoint_role)
        except Exception as exc:  # noqa: BLE001
            st, code = self._classify_backend_error(exc)
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=None,
                status=st,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code=code,
                safe_message=f"Could not access Windows default playback device: {exc}",
            )

        if endpoint is None or endpoint.state in {AudioEndpointState.DISCONNECTED, AudioEndpointState.NOT_PRESENT, AudioEndpointState.DISABLED}:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name if endpoint else None,
                status=SystemControlStatus.DEVICE_NOT_FOUND if endpoint is None else SystemControlStatus.DEVICE_UNAVAILABLE,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="NO_PLAYBACK_DEVICE" if endpoint is None else "ENDPOINT_DISCONNECTED",
                safe_message="No active default audio playback endpoint found.",
            )

        # Reject ambiguous custom device selection unless it matches the resolved default
        if request.target_device:
            needle = request.target_device.strip().lower()
            if needle not in {"default", "master", "system", "speakers"} and needle not in endpoint.display_name.lower():
                raise SystemDeviceError(
                    f"Target audio device '{request.target_device}' does not match active default endpoint '{endpoint.display_name}'.",
                    "DEVICE_NOT_FOUND",
                )

        if endpoint.volume_percent is None or not endpoint.supports_volume:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="ENDPOINT_VOLUME_UNSUPPORTED",
                safe_message=f"Endpoint '{endpoint.display_name}' does not support volume control.",
            )

        before_pct = endpoint.volume_percent
        before_mute = endpoint.muted

        if request.operation == SystemControlOperation.AUDIO_GET_VOLUME:
            mute_txt = " (muted)" if before_mute else ""
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=SystemControlStatus.SUCCESS_VERIFIED,
                verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                observed_value_before=before_pct,
                observed_value_after=before_pct,
                muted=before_mute,
                duration_ms=_ms(),
                details={"endpoint": endpoint.to_dict()},
                safe_message=f"Sir, current system volume {before_pct} percent hai{mute_txt}.",
            )

        if request.operation == SystemControlOperation.AUDIO_GET_MUTE:
            if before_mute is None or not endpoint.supports_mute:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=endpoint.display_name,
                    status=SystemControlStatus.UNSUPPORTED_OPERATION,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="MUTE_UNSUPPORTED",
                    safe_message=f"Endpoint '{endpoint.display_name}' does not expose mute state.",
                )
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=SystemControlStatus.SUCCESS_VERIFIED,
                verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                observed_value_before=before_mute,
                observed_value_after=before_mute,
                muted=before_mute,
                duration_ms=_ms(),
                details={"endpoint": endpoint.to_dict()},
                safe_message=(
                    f"Sir, system audio abhi mute hai (volume {before_pct}%)."
                    if before_mute
                    else f"Sir, system audio unmuted hai (volume {before_pct}%)."
                ),
            )

        # --- MUTE / UNMUTE ---
        if request.operation in {SystemControlOperation.AUDIO_MUTE, SystemControlOperation.AUDIO_UNMUTE}:
            if before_mute is None or not endpoint.supports_mute:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=endpoint.display_name,
                    status=SystemControlStatus.UNSUPPORTED_OPERATION,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="MUTE_UNSUPPORTED",
                    safe_message=f"Endpoint '{endpoint.display_name}' does not support mute control.",
                )
            want_mute = request.operation == SystemControlOperation.AUDIO_MUTE
            if before_mute == want_mute:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=endpoint.display_name,
                    status=SystemControlStatus.ALREADY_IN_REQUESTED_STATE,
                    verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                    requested_value=want_mute,
                    observed_value_before=before_mute,
                    observed_value_after=before_mute,
                    muted=before_mute,
                    duration_ms=_ms(),
                    safe_message="Sir, sound pehle se mute hai." if want_mute else "Sir, sound pehle se unmuted hai.",
                )

            # High-volume unmute safety check
            needs_confirm = (
                not want_mute
                and high_volume_confirmation_enabled
                and float(before_pct) > float(high_volume_threshold_percent)
            )
            if request.dry_run:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=endpoint.display_name,
                    status=SystemControlStatus.DRY_RUN_COMPLETED,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    requested_value=want_mute,
                    observed_value_before=before_mute,
                    muted=before_mute,
                    confirmation_required=needs_confirm,
                    duration_ms=_ms(),
                    safe_message=(
                        f"Dry-run: would {'mute' if want_mute else 'unmute'} '{endpoint.display_name}' "
                        f"(volume {before_pct}%). No audio state changed."
                    ),
                )

            if needs_confirm:
                if request.confirmation_reference:
                    self._confirmations.consume(
                        confirmation_id=request.confirmation_reference,
                        session_id=request.session_id,
                        expected_operation=request.operation,
                        expected_endpoint_reference=endpoint.endpoint_reference,
                    )
                else:
                    entry = self._confirmations.create(
                        session_id=request.session_id,
                        operation=request.operation,
                        target_percent=before_pct,
                        endpoint_reference=endpoint.endpoint_reference,
                    )
                    return SystemControlResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_reference=endpoint.display_name,
                        status=SystemControlStatus.REQUIRES_CONFIRMATION,
                        verification_level=SystemVerificationLevel.NOT_EXECUTED,
                        requested_value=want_mute,
                        observed_value_before=before_mute,
                        muted=before_mute,
                        confirmation_required=True,
                        confirmation_reference=entry.confirmation_id,
                        duration_ms=_ms(),
                        safe_message=(
                            f"Sir, volume abhi high ({before_pct}%) par set hai. "
                            "Kya aap unmute confirm karna chahte hain? (yes / no)"
                        ),
                    )

            if token is not None and token.is_set():
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=endpoint.display_name,
                    status=SystemControlStatus.CANCELLED,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="CANCELLED",
                    safe_message="Mute operation cancelled before execution.",
                )

            try:
                self._backend.write_mute(endpoint.endpoint_reference, want_mute)
            except Exception as exc:  # noqa: BLE001
                st, code = self._classify_backend_error(exc)
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=endpoint.display_name,
                    status=st,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code=code,
                    safe_message=f"Failed to update mute state: {exc}",
                )

            if not verify_after_write:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=endpoint.display_name,
                    status=SystemControlStatus.ACTION_REQUESTED_UNVERIFIED,
                    verification_level=SystemVerificationLevel.REQUEST_ACCEPTED,
                    requested_value=want_mute,
                    observed_value_before=before_mute,
                    side_effect_possible=True,
                    duration_ms=_ms(),
                    safe_message="Mute command submitted without read-back verification.",
                )

            try:
                after_scalar, after_mute, _ = self._backend.read_volume_and_mute(endpoint.endpoint_reference)
            except Exception as exc:  # noqa: BLE001
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=endpoint.display_name,
                    status=SystemControlStatus.ACTION_REQUESTED_UNVERIFIED,
                    verification_level=SystemVerificationLevel.UNVERIFIED,
                    requested_value=want_mute,
                    observed_value_before=before_mute,
                    side_effect_possible=True,
                    duration_ms=_ms(),
                    error_code="READBACK_FAILED",
                    safe_message=f"Mute request submitted, but read-back verification failed: {exc}",
                )

            st, v_lvl, note = verify_mute_readback(want_mute, after_mute)
            self._logger.info(
                "operation=%s requested=%s observed=%s status=%s",
                request.operation.value,
                want_mute,
                after_mute,
                st.value,
            )
            after_pct = scalar_to_percent(after_scalar)
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=st,
                verification_level=v_lvl,
                requested_value=want_mute,
                observed_value_before=before_mute,
                observed_value_after=after_mute,
                muted=after_mute,
                duration_ms=_ms(),
                side_effect_possible=True,
                warnings=[note] if note else [],
                safe_message=(
                    "Sir, system audio mute ho gaya hai."
                    if st == SystemControlStatus.SUCCESS_VERIFIED and after_mute
                    else (
                        f"Sir, system audio unmute ho gaya hai (volume {after_pct}%)."
                        if st == SystemControlStatus.SUCCESS_VERIFIED
                        else (note or "Mute read-back did not match requested state.")
                    )
                ),
            )

        # --- SET / INCREASE / DECREASE VOLUME ---
        warnings_list: list[str] = []
        if request.operation == SystemControlOperation.AUDIO_SET_VOLUME:
            target_pct = validate_volume_percent(
                request.arguments.get("percent"),
                min_percent=min_volume_percent,
                max_percent=max_volume_percent,
            )
        elif request.operation == SystemControlOperation.AUDIO_INCREASE_VOLUME:
            step = validate_step_percent(request.arguments.get("step"), default_step=default_step_percent)
            raw_target = float(before_pct) + float(step)
            if raw_target > max_volume_percent:
                warnings_list.append(f"Clamped target from {round(raw_target, 1)}% to upper bound {max_volume_percent}%.")
            target_pct = validate_volume_percent(min(raw_target, float(max_volume_percent)), min_percent=min_volume_percent, max_percent=max_volume_percent)
        elif request.operation == SystemControlOperation.AUDIO_DECREASE_VOLUME:
            step = validate_step_percent(request.arguments.get("step"), default_step=default_step_percent)
            raw_target = float(before_pct) - float(step)
            if raw_target < min_volume_percent:
                warnings_list.append(f"Clamped target from {round(raw_target, 1)}% to lower bound {min_volume_percent}%.")
            target_pct = validate_volume_percent(max(raw_target, float(min_volume_percent)), min_percent=min_volume_percent, max_percent=max_volume_percent)
        else:
            raise SystemValidationError(f"Unsupported audio operation '{request.operation}'.", "UNSUPPORTED_OPERATION")

        needs_high_confirm = (
            high_volume_confirmation_enabled
            and float(target_pct) > float(high_volume_threshold_percent)
            and float(target_pct) > float(before_pct)
        )

        if request.dry_run:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=SystemControlStatus.DRY_RUN_COMPLETED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                muted=before_mute,
                confirmation_required=needs_high_confirm,
                warnings=warnings_list,
                duration_ms=_ms(),
                safe_message=(
                    f"Dry-run: volume change {before_pct}% -> {target_pct}% on '{endpoint.display_name}' validated. "
                    "No audio state modified."
                ),
            )

        if abs(float(target_pct) - float(before_pct)) <= 0.1:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=SystemControlStatus.ALREADY_IN_REQUESTED_STATE,
                verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                observed_value_after=before_pct,
                muted=before_mute,
                warnings=warnings_list,
                duration_ms=_ms(),
                safe_message=f"Sir, volume pehle se {before_pct} percent par hai.",
            )

        if needs_high_confirm:
            if request.confirmation_reference:
                self._confirmations.consume(
                    confirmation_id=request.confirmation_reference,
                    session_id=request.session_id,
                    expected_operation=request.operation,
                    expected_endpoint_reference=endpoint.endpoint_reference,
                )
            else:
                entry = self._confirmations.create(
                    session_id=request.session_id,
                    operation=request.operation,
                    target_percent=target_pct,
                    endpoint_reference=endpoint.endpoint_reference,
                )
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=endpoint.display_name,
                    status=SystemControlStatus.REQUIRES_CONFIRMATION,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    requested_value=target_pct,
                    observed_value_before=before_pct,
                    muted=before_mute,
                    confirmation_required=True,
                    confirmation_reference=entry.confirmation_id,
                    warnings=warnings_list,
                    duration_ms=_ms(),
                    safe_message=(
                        f"Sir, {target_pct}% volume high safety threshold ({high_volume_threshold_percent}%) se zyada hai. "
                        "Confirm karein? (yes / no)"
                    ),
                )

        if token is not None and token.is_set():
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=SystemControlStatus.CANCELLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="CANCELLED",
                safe_message="Volume adjustment cancelled before write.",
            )

        target_scalar = percent_to_scalar(target_pct)
        try:
            self._backend.write_volume_scalar(endpoint.endpoint_reference, target_scalar)
        except Exception as exc:  # noqa: BLE001
            st, code = self._classify_backend_error(exc)
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=st,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                duration_ms=_ms(),
                error_code=code,
                safe_message=f"Audio volume write failed: {exc}",
            )

        if token is not None and token.is_set():
            # Cancelled after mutation — observe state cleanly without fabricating or auto-undoing
            after_val: int | float | None = None
            after_m = before_mute
            try:
                sc, am, _ = self._backend.read_volume_and_mute(endpoint.endpoint_reference)
                after_val = scalar_to_percent(sc)
                after_m = am
            except Exception:  # noqa: BLE001
                pass
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=SystemControlStatus.CANCELLED,
                verification_level=SystemVerificationLevel.UNVERIFIED if after_val is None else SystemVerificationLevel.STATE_READBACK_VERIFIED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                observed_value_after=after_val,
                muted=after_m,
                side_effect_possible=True,
                duration_ms=_ms(),
                error_code="CANCELLED_AFTER_WRITE",
                safe_message="Operation cancelled after audio write; actual state reported.",
            )

        if not verify_after_write:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=SystemControlStatus.ACTION_REQUESTED_UNVERIFIED,
                verification_level=SystemVerificationLevel.REQUEST_ACCEPTED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                side_effect_possible=True,
                duration_ms=_ms(),
                safe_message=f"Volume {target_pct}% request sent without read-back verification.",
            )

        try:
            after_scalar, after_mute, _ = self._backend.read_volume_and_mute(endpoint.endpoint_reference)
        except Exception as exc:  # noqa: BLE001
            st, _ = self._classify_backend_error(exc)
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=endpoint.display_name,
                status=SystemControlStatus.TARGET_CHANGED if st == SystemControlStatus.TARGET_CHANGED else SystemControlStatus.ACTION_REQUESTED_UNVERIFIED,
                verification_level=SystemVerificationLevel.UNVERIFIED,
                requested_value=target_pct,
                observed_value_before=before_pct,
                side_effect_possible=True,
                duration_ms=_ms(),
                error_code="ENDPOINT_CHANGED" if st == SystemControlStatus.TARGET_CHANGED else "READBACK_FAILED",
                safe_message=f"Volume change request submitted, but endpoint read-back failed: {exc}",
            )

        after_pct = scalar_to_percent(after_scalar)
        st, v_lvl, v_note = verify_percentage_readback(
            target_pct,
            after_pct,
            tolerance_percent=verification_tolerance_percent,
        )
        if v_note:
            warnings_list.append(v_note)
        if after_mute:
            warnings_list.append("Audio endpoint remains muted; volume level updated without unmuting.")

        self._logger.info(
            "operation=%s requested=%s observed=%s status=%s",
            request.operation.value,
            target_pct,
            after_pct,
            st.value,
        )

        if st == SystemControlStatus.SUCCESS_VERIFIED:
            msg = f"Bilkul sir, volume {after_pct} percent kar diya hai."
        elif st == SystemControlStatus.ADJUSTED_VALUE_VERIFIED:
            msg = f"Volume {after_pct} percent par set hua (requested {target_pct}%, hardware step ke karan adjusted)."
        else:
            msg = f"Volume {target_pct}% request bheja gaya, lekin read-back {after_pct}% mila (unverified)."

        return SystemControlResult(
            request_id=request.request_id,
            operation=request.operation,
            target_reference=endpoint.display_name,
            status=st,
            verification_level=v_lvl,
            requested_value=target_pct,
            observed_value_before=before_pct,
            observed_value_after=after_pct,
            muted=after_mute,
            duration_ms=_ms(),
            side_effect_possible=True,
            warnings=warnings_list,
            error_code="READBACK_MISMATCH" if st == SystemControlStatus.ACTION_REQUESTED_UNVERIFIED else None,
            safe_message=msg,
        )
