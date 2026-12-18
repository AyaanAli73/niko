"""Public battery diagnostics and restricted Windows power policy facade (`power`)."""

from __future__ import annotations

import logging
import threading

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.system_control.battery_service import BatteryService
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlRequest,
    SystemControlResult,
)
from jarvis_lite.tools.system_control.power_controller import PowerController
from jarvis_lite.tools.windows_native.power_api import (
    PowerNativeBackendProtocol,
    WindowsPowerBackend,
)


class PowerToolService:
    """Exposes read-only battery/power status and confirmation-gated power policy checks."""

    def __init__(
        self,
        *,
        config: JarvisConfig | None = None,
        battery_service: BatteryService | None = None,
        power_backend: PowerNativeBackendProtocol | None = None,
        power_controller: PowerController | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._config = config
        self._battery = battery_service or BatteryService()
        self._backend = power_backend or WindowsPowerBackend()
        self._controller = power_controller or PowerController(self._backend, logger=logger)

    @property
    def power_controller(self) -> PowerController:
        return self._controller

    def battery_status(self, *, session_id: str = "") -> SystemControlResult:
        enabled = self._config.battery.enabled if self._config is not None else True
        return self._battery.execute(
            SystemControlRequest(
                operation=SystemControlOperation.BATTERY_STATUS,
                session_id=session_id,
            ),
            battery_enabled=enabled,
        )

    def power_status(self, *, session_id: str = "") -> SystemControlResult:
        return self._battery.execute(
            SystemControlRequest(
                operation=SystemControlOperation.POWER_STATUS,
                session_id=session_id,
            ),
            battery_enabled=True,
        )

    def _run_power(
        self,
        op: SystemControlOperation,
        *,
        dry_run: bool = False,
        force: bool = False,
        confirmation_reference: str | None = None,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        kwargs: dict[str, bool] = {}
        if self._config is not None:
            pw = self._config.power
            kwargs = {
                "power_enabled": pw.enabled,
                "allow_lock": pw.allow_lock,
                "allow_sleep": pw.allow_sleep,
                "allow_hibernate": pw.allow_hibernate,
                "allow_shutdown": pw.allow_shutdown,
                "allow_restart": pw.allow_restart,
                "allow_sign_out": pw.allow_sign_out,
                "allow_system_shutdown_security": self._config.security.allow_system_shutdown,
                "require_confirmation": pw.require_confirmation,
                "allow_force_actions": pw.allow_force_actions,
            }
        return self._controller.execute(
            SystemControlRequest(
                operation=op,
                arguments={"force": force},
                dry_run=dry_run,
                confirmation_reference=confirmation_reference,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            ),
            **kwargs,
        )

    def lock(self, *, dry_run: bool = False, confirmation_reference: str | None = None, session_id: str = "", input_source: str = "CLI_INTERACTIVE") -> SystemControlResult:
        return self._run_power(SystemControlOperation.POWER_LOCK, dry_run=dry_run, confirmation_reference=confirmation_reference, session_id=session_id, input_source=input_source)

    def sleep(self, *, dry_run: bool = False, confirmation_reference: str | None = None, session_id: str = "", input_source: str = "CLI_INTERACTIVE") -> SystemControlResult:
        return self._run_power(SystemControlOperation.POWER_SLEEP, dry_run=dry_run, confirmation_reference=confirmation_reference, session_id=session_id, input_source=input_source)

    def hibernate(self, *, dry_run: bool = False, confirmation_reference: str | None = None, session_id: str = "", input_source: str = "CLI_INTERACTIVE") -> SystemControlResult:
        return self._run_power(SystemControlOperation.POWER_HIBERNATE, dry_run=dry_run, confirmation_reference=confirmation_reference, session_id=session_id, input_source=input_source)

    def shutdown(self, *, dry_run: bool = False, force: bool = False, confirmation_reference: str | None = None, session_id: str = "", input_source: str = "CLI_INTERACTIVE") -> SystemControlResult:
        return self._run_power(SystemControlOperation.POWER_SHUTDOWN, dry_run=dry_run, force=force, confirmation_reference=confirmation_reference, session_id=session_id, input_source=input_source)

    def restart(self, *, dry_run: bool = False, force: bool = False, confirmation_reference: str | None = None, session_id: str = "", input_source: str = "CLI_INTERACTIVE") -> SystemControlResult:
        return self._run_power(SystemControlOperation.POWER_RESTART, dry_run=dry_run, force=force, confirmation_reference=confirmation_reference, session_id=session_id, input_source=input_source)

    def sign_out(self, *, dry_run: bool = False, confirmation_reference: str | None = None, session_id: str = "", input_source: str = "CLI_INTERACTIVE") -> SystemControlResult:
        return self._run_power(SystemControlOperation.POWER_SIGN_OUT, dry_run=dry_run, confirmation_reference=confirmation_reference, session_id=session_id, input_source=input_source)
