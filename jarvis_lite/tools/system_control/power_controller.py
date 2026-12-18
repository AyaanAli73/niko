"""Restricted Windows power controller enforcing dry-run, policy locks, and single-use confirmation."""

from __future__ import annotations

import logging
import platform
import time
from collections.abc import Callable

from jarvis_lite.tools.system_control.errors import (
    SystemConfirmationError,
    SystemPermissionError,
)
from jarvis_lite.tools.system_control.models import (
    SystemControlRequest,
    SystemControlResult,
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.system_control.power_policy import (
    PowerConfirmationManager,
    evaluate_power_policy,
)
from jarvis_lite.tools.windows_native.power_api import PowerNativeBackendProtocol

DIRECT_USER_SOURCES = frozenset({"CLI_INTERACTIVE", "CLI_ONESHOT", "DESKTOP_GUI", "VOICE"})


class PowerController:
    """Enforces restricted-by-default power policy; never bypasses confirmation."""

    def __init__(
        self,
        backend: PowerNativeBackendProtocol,
        *,
        confirmations: PowerConfirmationManager | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        self._backend = backend
        self._confirmations = confirmations or PowerConfirmationManager(clock_fn=clock_fn)
        self._clock = clock_fn
        self._logger = logger or logging.getLogger("jarvis_lite.tools.power")

    @property
    def confirmations(self) -> PowerConfirmationManager:
        return self._confirmations

    def execute(
        self,
        request: SystemControlRequest,
        *,
        power_enabled: bool = False,
        allow_lock: bool = False,
        allow_sleep: bool = False,
        allow_hibernate: bool = False,
        allow_shutdown: bool = False,
        allow_restart: bool = False,
        allow_sign_out: bool = False,
        allow_system_shutdown_security: bool = False,
        require_confirmation: bool = True,
        allow_force_actions: bool = False,
    ) -> SystemControlResult:
        t0 = self._clock()

        def _ms() -> float:
            return round((self._clock() - t0) * 1000.0, 2)

        if request.cancellation_token is not None and request.cancellation_token.is_set():
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="windows_power",
                status=SystemControlStatus.CANCELLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="CANCELLED",
                safe_message="Power operation cancelled before execution.",
            )

        force_req = bool(request.arguments.get("force", False))
        try:
            policy = evaluate_power_policy(
                request.operation,
                power_enabled=power_enabled,
                allow_lock=allow_lock,
                allow_sleep=allow_sleep,
                allow_hibernate=allow_hibernate,
                allow_shutdown=allow_shutdown,
                allow_restart=allow_restart,
                allow_sign_out=allow_sign_out,
                allow_system_shutdown_security=allow_system_shutdown_security,
                require_confirmation=require_confirmation,
                allow_force_actions=allow_force_actions,
                force_requested=force_req,
            )
        except SystemPermissionError as exc:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="windows_power",
                status=SystemControlStatus.PERMISSION_DENIED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                confirmation_required=True,
                duration_ms=_ms(),
                error_code=exc.error_code,
                safe_message=str(exc),
            )

        if request.dry_run:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="windows_power",
                status=SystemControlStatus.DRY_RUN_COMPLETED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                confirmation_required=policy.confirmation_required,
                duration_ms=_ms(),
                details={
                    "allowed_to_request": policy.allowed,
                    "power_enabled": policy.power_enabled,
                    "operation_permitted": policy.operation_permitted,
                    "confirmation_required": policy.confirmation_required,
                    "blocking_reason": None if policy.allowed else policy.reason,
                    "disruptive_effects": policy.disruptive_summary,
                },
                safe_message=(
                    f"Dry-run: {request.operation.value} evaluated. {policy.disruptive_summary} "
                    + (f"Blocked: {policy.reason}" if not policy.allowed else "Requires explicit confirmation.")
                ),
            )

        if not policy.allowed:
            st = (
                SystemControlStatus.FEATURE_DISABLED
                if policy.error_code == "FEATURE_DISABLED"
                else SystemControlStatus.PERMISSION_DENIED
            )
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="windows_power",
                status=st,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                confirmation_required=True,
                duration_ms=_ms(),
                error_code=policy.error_code,
                safe_message=policy.reason,
            )

        # Require direct interactive/user input source (reject untrusted/internal bypasses)
        if request.input_source not in DIRECT_USER_SOURCES:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="windows_power",
                status=SystemControlStatus.PERMISSION_DENIED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                confirmation_required=True,
                duration_ms=_ms(),
                error_code="UNTRUSTED_INPUT_SOURCE",
                safe_message="Power operations require a direct user request; untrusted/internal sources are denied.",
            )

        if platform.system() != "Windows":
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="windows_power",
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="UNSUPPORTED_OS",
                safe_message="Windows power operations are only supported on Windows.",
            )

        # Must hold and consume a valid single-use, session-bound confirmation
        if not request.confirmation_reference:
            if not request.session_id:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference="windows_power",
                    status=SystemControlStatus.REQUIRES_CONFIRMATION,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    confirmation_required=True,
                    duration_ms=_ms(),
                    error_code="CONFIRMATION_REQUIRED",
                    safe_message=f"{policy.disruptive_summary} Interactive session confirmation is required.",
                )
            entry = self._confirmations.create(
                session_id=request.session_id,
                operation=request.operation,
            )
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="windows_power",
                status=SystemControlStatus.REQUIRES_CONFIRMATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                confirmation_required=True,
                confirmation_reference=entry.confirmation_id,
                duration_ms=_ms(),
                safe_message=(
                    f"Sir, is operation se aapka unsaved work interrupt ho sakta hai ({policy.disruptive_summary}). "
                    f"Please type 'confirm {request.operation.value.replace('POWER_', '').lower()}' or 'no'."
                ),
            )

        # Consume single-use confirmation before proceeding
        try:
            self._confirmations.consume(
                confirmation_id=request.confirmation_reference,
                session_id=request.session_id,
                expected_operation=request.operation,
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
                target_reference="windows_power",
                status=st,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                confirmation_required=True,
                duration_ms=_ms(),
                error_code=exc.error_code,
                safe_message=str(exc),
            )

        # Final policy + cancellation revalidation right before adapter sink
        if request.cancellation_token is not None and request.cancellation_token.is_set():
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="windows_power",
                status=SystemControlStatus.CANCELLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="CANCELLED",
                safe_message="Power operation cancelled before OS request.",
            )

        action_name = request.operation.value.replace("POWER_", "").lower()
        ok, msg = self._backend.execute_power_transition(action_name)
        self._logger.info("operation=%s ok=%s", request.operation.value, ok)
        if not ok:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="windows_power",
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="POWER_EXECUTION_DISABLED",
                safe_message=msg,
            )

        return SystemControlResult(
            request_id=request.request_id,
            operation=request.operation,
            target_reference="windows_power",
            status=SystemControlStatus.ACTION_REQUESTED_UNVERIFIED,
            verification_level=SystemVerificationLevel.REQUEST_ACCEPTED,
            side_effect_possible=True,
            duration_ms=_ms(),
            safe_message=msg,
        )
