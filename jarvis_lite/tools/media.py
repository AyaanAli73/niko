"""Public optional media session control facade (`media`)."""

from __future__ import annotations

import logging
import threading

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.system_control.media_controller import MediaController
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlRequest,
    SystemControlResult,
)
from jarvis_lite.tools.windows_native.media_backend import (
    MediaBackendProtocol,
    WindowsMediaBackend,
)


class MediaToolService:
    """Facade exposing status, play, pause, next, and previous with safe target checks."""

    def __init__(
        self,
        *,
        config: JarvisConfig | None = None,
        backend: MediaBackendProtocol | None = None,
        controller: MediaController | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._config = config
        self._backend = backend or WindowsMediaBackend()
        self._controller = controller or MediaController(self._backend, logger=logger)

    def _policy_kwargs(self) -> dict[str, object]:
        if self._config is None:
            return {}
        med = self._config.media
        return {
            "automation_enabled": self._config.automation.enabled,
            "system_controls_enabled": self._config.automation.system_controls_enabled,
            "media_enabled": med.enabled,
            "allow_global_media_key_fallback": med.allow_global_media_key_fallback,
            "require_target_when_ambiguous": med.require_target_when_ambiguous,
        }

    def _run(
        self,
        op: SystemControlOperation,
        *,
        target: str | None = None,
        dry_run: bool = False,
        session_id: str = "",
        cancellation_token: threading.Event | None = None,
    ) -> SystemControlResult:
        timeout = float(self._config.media.operation_timeout_seconds) if self._config is not None else 5.0
        return self._controller.execute(
            SystemControlRequest(
                operation=op,
                target_device=target,
                dry_run=dry_run,
                timeout_seconds=timeout,
                session_id=session_id,
                cancellation_token=cancellation_token,
            ),
            **self._policy_kwargs(),
        )

    def status(self, *, session_id: str = "") -> SystemControlResult:
        return self._run(SystemControlOperation.MEDIA_STATUS, session_id=session_id)

    def play(self, *, target: str | None = None, dry_run: bool = False, session_id: str = "") -> SystemControlResult:
        return self._run(SystemControlOperation.MEDIA_PLAY, target=target, dry_run=dry_run, session_id=session_id)

    def pause(self, *, target: str | None = None, dry_run: bool = False, session_id: str = "") -> SystemControlResult:
        return self._run(SystemControlOperation.MEDIA_PAUSE, target=target, dry_run=dry_run, session_id=session_id)

    def next(self, *, target: str | None = None, dry_run: bool = False, session_id: str = "") -> SystemControlResult:
        return self._run(SystemControlOperation.MEDIA_NEXT, target=target, dry_run=dry_run, session_id=session_id)

    def previous(self, *, target: str | None = None, dry_run: bool = False, session_id: str = "") -> SystemControlResult:
        return self._run(SystemControlOperation.MEDIA_PREVIOUS, target=target, dry_run=dry_run, session_id=session_id)
