"""Public Core Audio tool facade (`audio`) reusable across CLI, voice, AI, and UI."""

from __future__ import annotations

import logging
import threading

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.system_control.audio_controller import AudioController
from jarvis_lite.tools.system_control.audio_devices import AudioDeviceService
from jarvis_lite.tools.system_control.models import (
    AudioEndpointInfo,
    SystemControlOperation,
    SystemControlRequest,
    SystemControlResult,
)
from jarvis_lite.tools.windows_native.audio_backend import (
    AudioBackendProtocol,
    PycawAudioBackend,
)


class AudioToolService:
    """Reusable audio volume, mute, and playback endpoint facade."""

    def __init__(
        self,
        *,
        config: JarvisConfig | None = None,
        backend: AudioBackendProtocol | None = None,
        controller: AudioController | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._config = config
        self._backend = backend or PycawAudioBackend()
        self._controller = controller or AudioController(self._backend, logger=logger)
        self._devices = AudioDeviceService(self._backend)

    @property
    def controller(self) -> AudioController:
        return self._controller

    def _policy_kwargs(self) -> dict[str, object]:
        if self._config is None:
            return {}
        aud = self._config.audio
        return {
            "automation_enabled": self._config.automation.enabled,
            "system_controls_enabled": self._config.automation.system_controls_enabled,
            "audio_enabled": aud.enabled,
            "endpoint_role": aud.endpoint_role,
            "default_step_percent": aud.default_step_percent,
            "min_volume_percent": aud.min_volume_percent,
            "max_volume_percent": aud.max_volume_percent,
            "high_volume_confirmation_enabled": aud.high_volume_confirmation_enabled,
            "high_volume_threshold_percent": aud.high_volume_threshold_percent,
            "verify_after_write": aud.verify_after_write,
            "verification_tolerance_percent": aud.verification_tolerance_percent,
        }

    def _timeout(self) -> float:
        return float(self._config.audio.operation_timeout_seconds) if self._config is not None else 3.0

    def get_default_device(self) -> AudioEndpointInfo | None:
        role = self._config.audio.endpoint_role if self._config is not None else "multimedia"
        return self._devices.get_default_endpoint(role=role)

    def list_devices(
        self,
        *,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_LIST_DEVICES,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def get_volume(
        self,
        *,
        target_device: str | None = None,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_GET_VOLUME,
                target_device=target_device,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def set_volume(
        self,
        percent: int | float | str,
        *,
        target_device: str | None = None,
        dry_run: bool = False,
        confirmation_reference: str | None = None,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_SET_VOLUME,
                target_device=target_device,
                arguments={"percent": percent},
                dry_run=dry_run,
                timeout_seconds=self._timeout(),
                confirmation_reference=confirmation_reference,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def increase_volume(
        self,
        percent: int | float | None = None,
        *,
        target_device: str | None = None,
        dry_run: bool = False,
        confirmation_reference: str | None = None,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_INCREASE_VOLUME,
                target_device=target_device,
                arguments={"step": percent},
                dry_run=dry_run,
                timeout_seconds=self._timeout(),
                confirmation_reference=confirmation_reference,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def decrease_volume(
        self,
        percent: int | float | None = None,
        *,
        target_device: str | None = None,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_DECREASE_VOLUME,
                target_device=target_device,
                arguments={"step": percent},
                dry_run=dry_run,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def get_mute_state(
        self,
        *,
        target_device: str | None = None,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_GET_MUTE,
                target_device=target_device,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def mute(
        self,
        *,
        target_device: str | None = None,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_MUTE,
                target_device=target_device,
                dry_run=dry_run,
                timeout_seconds=self._timeout(),
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def unmute(
        self,
        *,
        target_device: str | None = None,
        dry_run: bool = False,
        confirmation_reference: str | None = None,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        return self._controller.execute(
            SystemControlRequest(
                operation=SystemControlOperation.AUDIO_UNMUTE,
                target_device=target_device,
                dry_run=dry_run,
                timeout_seconds=self._timeout(),
                confirmation_reference=confirmation_reference,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )
