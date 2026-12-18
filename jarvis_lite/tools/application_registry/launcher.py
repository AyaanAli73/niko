"""Safe application launch orchestrator with validation, budgets, and verification."""

from __future__ import annotations

import logging
import platform
import time
from collections.abc import Callable
from pathlib import Path

from jarvis_lite.core.resource_budget import ResourceBudgetManager, take_resource_snapshot
from jarvis_lite.tools.application_registry.errors import (
    ApplicationLaunchError,
    ExecutableValidationError,
)
from jarvis_lite.tools.application_registry.models import (
    ApplicationLaunchRequest,
    ApplicationLaunchResult,
    ApplicationLaunchStatus,
    DiscoveryAvailability,
    ExistingInstancePolicy,
)
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
from jarvis_lite.tools.application_registry.validation import (
    validate_executable_target,
    validate_fixed_arguments,
)
from jarvis_lite.tools.application_registry.verification import LaunchVerifier
from jarvis_lite.tools.application_registry.windows.launch_methods import (
    launch_approved_target,
)


class ApplicationLauncher:
    """Executes validated, bounded Windows application launches."""

    def __init__(
        self,
        *,
        resolver: ApplicationResolver,
        verifier: LaunchVerifier | None = None,
        launch_fn: Callable[..., int | None] = launch_approved_target,
        logger: logging.Logger | None = None,
    ) -> None:
        self._resolver = resolver
        self._verifier = verifier or LaunchVerifier()
        self._launch_fn = launch_fn
        self._logger = logger or logging.getLogger("jarvis_lite.tools.apps")

    def open_application(
        self,
        request: ApplicationLaunchRequest,
        *,
        automation_enabled: bool = True,
        application_launch_enabled: bool = True,
        applications_enabled: bool = True,
        verify_window_when_available: bool = True,
        verification_interval_ms: int = 300,
        resource_budget_manager: ResourceBudgetManager | None = None,
        language: str = "english",
        address_user_as: str = "sir",
    ) -> ApplicationLaunchResult:
        start = time.perf_counter()

        def _elapsed() -> float:
            return round((time.perf_counter() - start) * 1000.0, 2)

        if request.cancellation_token is not None and request.cancellation_token.is_set():
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=None,
                display_name=request.app_id_or_alias,
                status=ApplicationLaunchStatus.CANCELLED,
                dry_run=request.dry_run,
                duration_ms=_elapsed(),
                error_code="CANCELLED_BEFORE_LAUNCH",
                message="Application launch was cancelled before execution.",
            )

        if platform.system() != "Windows":
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=None,
                display_name=request.app_id_or_alias,
                status=ApplicationLaunchStatus.UNSUPPORTED_PLATFORM,
                dry_run=request.dry_run,
                duration_ms=_elapsed(),
                error_code="UNSUPPORTED_PLATFORM",
                message="Application launching is only supported on Windows.",
            )

        if not (automation_enabled and application_launch_enabled and applications_enabled):
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=None,
                display_name=request.app_id_or_alias,
                status=ApplicationLaunchStatus.DISABLED,
                dry_run=request.dry_run,
                duration_ms=_elapsed(),
                error_code="APPLICATION_LAUNCH_DISABLED",
                message="Application launching is currently disabled in configuration.",
            )

        resolution = self._resolver.resolve(request.app_id_or_alias)
        if not resolution.found or resolution.definition is None or resolution.discovery is None:
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=None,
                display_name=request.app_id_or_alias,
                status=ApplicationLaunchStatus.INVALID_APPLICATION,
                dry_run=request.dry_run,
                duration_ms=_elapsed(),
                error_code=resolution.error_code or "UNKNOWN_APPLICATION",
                message=resolution.message,
            )

        defn = resolution.definition
        disc = resolution.discovery

        if disc.availability == DiscoveryAvailability.DISABLED:
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=defn.app_id,
                display_name=defn.display_name,
                status=ApplicationLaunchStatus.DISABLED,
                dry_run=request.dry_run,
                duration_ms=_elapsed(),
                error_code="APPLICATION_DISABLED",
                message=f"{defn.display_name} is disabled in the application registry.",
            )

        if disc.availability in {DiscoveryAvailability.NOT_INSTALLED, DiscoveryAvailability.NOT_FOUND}:
            msg = (
                f"{address_user_as.capitalize()}, mujhe is computer par {defn.display_name} ki supported installation nahi mili."
                if language == "hinglish"
                else f"No supported installation of {defn.display_name} was found on this computer, {address_user_as}."
            )
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=defn.app_id,
                display_name=defn.display_name,
                status=ApplicationLaunchStatus.NOT_INSTALLED,
                dry_run=request.dry_run,
                duration_ms=_elapsed(),
                error_code="NOT_INSTALLED",
                message=msg,
            )

        if disc.availability == DiscoveryAvailability.INVALID_TARGET or disc.launch_method is None:
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=defn.app_id,
                display_name=defn.display_name,
                status=ApplicationLaunchStatus.UNSAFE_TARGET,
                dry_run=request.dry_run,
                duration_ms=_elapsed(),
                warnings=list(disc.warnings),
                error_code="INVALID_TARGET",
                message=f"Target validation failed for {defn.display_name}.",
            )

        # Revalidate target & arguments immediately before launch/dry-run
        validated_exe: Path | None = None
        try:
            if disc.executable_path:
                validated_exe = validate_executable_target(disc.executable_path, defn)
            fixed_args = validate_fixed_arguments(defn.default_arguments)
        except ExecutableValidationError as exc:
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=defn.app_id,
                display_name=defn.display_name,
                status=ApplicationLaunchStatus.UNSAFE_TARGET,
                dry_run=request.dry_run,
                duration_ms=_elapsed(),
                error_code=exc.error_code,
                message=str(exc),
            )

        # Dry-run exits before any process observation/spawning side effects
        if request.dry_run:
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=defn.app_id,
                display_name=defn.display_name,
                status=ApplicationLaunchStatus.DRY_RUN_VALID,
                launch_method=disc.launch_method.value,
                dry_run=True,
                verification_evidence=[f"discovery:{disc.discovery_source}", "target_validated"],
                duration_ms=_elapsed(),
                warnings=list(disc.warnings),
                message=f"{defn.display_name} is installed and passed validation. Dry-run completed; no application was launched.",
            )

        # Resource check (lightweight warning if system RAM is low)
        warnings: list[str] = list(disc.warnings)
        if resource_budget_manager is not None:
            snap = take_resource_snapshot()
            dec = resource_budget_manager.evaluate_operation(
                "browser_automation" if defn.category.value == "BROWSER" else "command_processing",
                estimated_ram_mb=256.0 if defn.category.value == "BROWSER" else 64.0,
                snapshot=snap,
            )
            if dec.decision in {"DEFERRED", "REJECTED"}:
                warnings.extend(dec.reasons)
                return ApplicationLaunchResult(
                    request_id=request.request_id,
                    app_id=defn.app_id,
                    display_name=defn.display_name,
                    status=ApplicationLaunchStatus.RESOURCE_DEFERRED,
                    launch_method=disc.launch_method.value,
                    duration_ms=_elapsed(),
                    warnings=warnings,
                    error_code="RESOURCE_DEFERRED",
                    message=f"Available RAM is too low to safely launch {defn.display_name}. " + "; ".join(dec.reasons),
                )

        # Existing-instance check
        pre_procs, pre_windows = self._verifier.observe_existing(
            defn, executable_path=str(validated_exe) if validated_exe else None
        )
        pre_pids = {p.pid for p in pre_procs}
        pre_hwnds = [w.hwnd for w in pre_windows]

        if pre_procs and request.launch_policy in {
            ExistingInstancePolicy.REUSE_OR_REPORT_EXISTING,
            ExistingInstancePolicy.LAUNCH_IF_NOT_RUNNING,
        }:
            if pre_hwnds:
                msg = (
                    f"{address_user_as.capitalize()}, {defn.display_name} pehle se open hai."
                    if language == "hinglish"
                    else f"{defn.display_name} is already open, {address_user_as}."
                )
                return ApplicationLaunchResult(
                    request_id=request.request_id,
                    app_id=defn.app_id,
                    display_name=defn.display_name,
                    status=ApplicationLaunchStatus.ALREADY_RUNNING_VERIFIED,
                    launch_method=disc.launch_method.value,
                    verified_pids=list(pre_pids),
                    verified_window_ids=pre_hwnds,
                    already_running=True,
                    verification_evidence=[f"existing_pids:{len(pre_pids)}", f"visible_windows:{len(pre_hwnds)}"],
                    duration_ms=_elapsed(),
                    warnings=warnings,
                    message=msg,
                )
            if request.launch_policy == ExistingInstancePolicy.LAUNCH_IF_NOT_RUNNING:
                return ApplicationLaunchResult(
                    request_id=request.request_id,
                    app_id=defn.app_id,
                    display_name=defn.display_name,
                    status=ApplicationLaunchStatus.RUNNING_NO_WINDOW_VERIFIED,
                    launch_method=disc.launch_method.value,
                    verified_pids=list(pre_pids),
                    already_running=True,
                    verification_evidence=[f"existing_pids:{len(pre_pids)}", "no_visible_window"],
                    duration_ms=_elapsed(),
                    warnings=warnings,
                    message=f"{defn.display_name} has a running background process, but no visible window was observed.",
                )

        # Final pre-launch cancellation check
        if request.cancellation_token is not None and request.cancellation_token.is_set():
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=defn.app_id,
                display_name=defn.display_name,
                status=ApplicationLaunchStatus.CANCELLED,
                duration_ms=_elapsed(),
                error_code="CANCELLED_BEFORE_LAUNCH",
                message="Application launch was cancelled before spawning process.",
            )

        # Execute approved launch
        try:
            spawned_pid = self._launch_fn(
                launch_method=disc.launch_method,
                executable_path=validated_exe,
                default_arguments=fixed_args,
                broker_target_uri=defn.broker_target_uri,
                packaged_aumid=defn.packaged_aumid,
            )
        except ApplicationLaunchError as exc:
            status = (
                ApplicationLaunchStatus.PERMISSION_DENIED
                if exc.error_code == "PERMISSION_DENIED"
                else ApplicationLaunchStatus.FAILED
            )
            self._logger.error("app=%s status=%s code=%s", defn.app_id, status.value, exc.error_code)
            return ApplicationLaunchResult(
                request_id=request.request_id,
                app_id=defn.app_id,
                display_name=defn.display_name,
                status=status,
                launch_method=disc.launch_method.value,
                duration_ms=_elapsed(),
                warnings=warnings,
                error_code=exc.error_code,
                message=str(exc),
            )

        # Bounded verification
        outcome = self._verifier.verify_launch(
            defn,
            launched_pid=spawned_pid,
            pre_launch_pids=pre_pids,
            executable_path=str(validated_exe) if validated_exe else None,
            timeout_seconds=request.timeout_seconds,
            poll_interval_seconds=verification_interval_ms / 1000.0,
            require_window=verify_window_when_available,
            cancellation_token=request.cancellation_token,
        )

        duration = _elapsed()
        self._logger.info("app=%s status=%s duration_ms=%s", defn.app_id, outcome.status.value, duration)

        if outcome.status == ApplicationLaunchStatus.LAUNCHED_VERIFIED:
            if language == "hindi":
                msg = f"{address_user_as}, {defn.display_name} खुल गया है।"
            elif language == "hinglish":
                msg = f"Bilkul {address_user_as}, {defn.display_name} open ho gaya hai."
            else:
                msg = f"Certainly, {address_user_as}. {defn.display_name} is open."
        elif outcome.status == ApplicationLaunchStatus.CANCELLED:
            msg = f"Application launch verification was cancelled. {defn.display_name} may already be open."
        elif outcome.status == ApplicationLaunchStatus.RUNNING_NO_WINDOW_VERIFIED:
            msg = f"{defn.display_name} process is running, but no visible window was verified yet."
        else:
            msg = f"{address_user_as.capitalize()}, I sent the launch request for {defn.display_name}, but could not verify its window."

        return ApplicationLaunchResult(
            request_id=request.request_id,
            app_id=defn.app_id,
            display_name=defn.display_name,
            status=outcome.status,
            launch_method=disc.launch_method.value,
            launched_pid=spawned_pid,
            verified_pids=outcome.verified_pids,
            verified_window_ids=outcome.verified_window_ids,
            already_running=False,
            verification_evidence=outcome.evidence,
            duration_ms=duration,
            warnings=warnings,
            error_code="VERIFICATION_CANCELLED" if outcome.cancelled else None,
            message=msg,
        )
