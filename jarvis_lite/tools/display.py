"""Public display brightness tool facade (`display`) reusable across CLI, voice, and AI."""

from __future__ import annotations

import logging
import threading

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.system_control.brightness_controller import BrightnessController
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlRequest,
    SystemControlResult,
)
from jarvis_lite.tools.windows_native.display_backend import (
    DisplayBackendProtocol,
    WindowsDisplayBackend,
)


class DisplayToolService:
    """Facade exposing list_displays, get_brightness, set_brightness, increase/decrease."""

    def __init__(
        self,
        *,
        config: JarvisConfig | None = None,
        backend: DisplayBackendProtocol | None = None,
        controller: BrightnessController | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._config = config
        self._backend = backend or WindowsDisplayBackend()
        self._controller = controller or BrightnessController(self._backend, logger=logger)

    def _policy_kwargs(self) -> dict[str, object]:
        if self._config is None:
            return {}
        disp = self._config.display
        return {
            "automation_enabled": self._config.automation.enabled,
            "system_controls_enabled": self._config.automation.system_controls_enabled,
            "display_enabled": disp.enabled,
            "preferred_backend": disp.backend,
            "default_step_percent": disp.default_step_percent,
            "min_brightness_percent": disp.min_brightness_percent,
            "max_brightness_percent": disp.max_brightness_percent,
            "verify_after_write": disp.verify_after_write,
        }

    def _timeout(self) -> float:
        return float(self._config.display.operation_timeout_seconds) if self._config is not None else 5.0

    def list_displays(
        self,
        *,
        session_id: str = "",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.DISPLAY_LIST,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def get_brightness(
        self,
        *,
        target_display: str | None = None,
        session_id: str = "",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.DISPLAY_GET_BRIGHTNESS,
                target_device=target_display,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def set_brightness(
        self,
        percent: int | float | str,
        *,
        target_display: str | None = None,
        dry_run: bool = False,
        session_id: str = "",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.DISPLAY_SET_BRIGHTNESS,
                target_device=target_display,
                arguments={"percent": percent},
                dry_run=dry_run,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def increase_brightness(
        self,
        percent: int | float | None = None,
        *,
        target_display: str | None = None,
        dry_run: bool = False,
        session_id: str = "",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.DISPLAY_INCREASE_BRIGHTNESS,
                target_device=target_display,
                arguments={"step": percent},
                dry_run=dry_run,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def decrease_brightness(
        self,
        percent: int | float | None = None,
        *,
        target_display: str | None = None,
        dry_run: bool = False,
        session_id: str = "",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.DISPLAY_DECREASE_BRIGHTNESS,
                target_device=target_display,
                arguments={"step": percent},
                dry_run=dry_run,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )
