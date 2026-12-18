"""Public keyboard and text typing facade (`keyboard`) reusable across CLI, voice, AI, and UI."""

from __future__ import annotations

import logging
import threading

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.input_control.executor import InputExecutor
from jarvis_lite.tools.input_control.factory import (
    create_default_input_executor,
    policy_kwargs_from_config,
)
from jarvis_lite.tools.input_control.models import (
    InputActionRequest,
    InputActionResult,
    InputOperation,
)


class KeyboardToolService:
    """Facade exposing press, shortcut, repeat, type_text, and emergency stop."""

    def __init__(
        self,
        *,
        config: JarvisConfig | None = None,
        executor: InputExecutor | None = None,
        app_registry: ApplicationRegistry | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._config = config
        self._executor = executor or create_default_input_executor(
            config=config,
            app_registry=app_registry,
            logger=logger,
        )

    @property
    def executor(self) -> InputExecutor:
        return self._executor

    def _run(self, request: InputActionRequest) -> InputActionResult:
        return self._executor.execute(request, **policy_kwargs_from_config(self._config))

    def press(
        self,
        key: str,
        *,
        target: str,
        count: int = 1,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        op = InputOperation.KEY_REPEAT if count > 1 else InputOperation.KEY_PRESS
        return self._run(
            InputActionRequest(
                operation=op,
                target=target,
                arguments={"key": key, "count": int(count)},
                timeout_seconds=float(self._config.input_control.action_timeout_seconds) if self._config else 10.0,
                dry_run=dry_run,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def repeat(
        self,
        key: str,
        count: int,
        *,
        target: str,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        return self.press(
            key,
            target=target,
            count=count,
            dry_run=dry_run,
            session_id=session_id,
            input_source=input_source,
            cancellation_token=cancellation_token,
        )

    def shortcut(
        self,
        shortcut_spec: str,
        *,
        target: str,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        return self._run(
            InputActionRequest(
                operation=InputOperation.KEY_SHORTCUT,
                target=target,
                arguments={"shortcut": shortcut_spec},
                timeout_seconds=float(self._config.input_control.action_timeout_seconds) if self._config else 10.0,
                dry_run=dry_run,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def type_text(
        self,
        text: str,
        *,
        target: str,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        return self._run(
            InputActionRequest(
                operation=InputOperation.TYPE_TEXT,
                target=target,
                arguments={"text": text},
                timeout_seconds=float(self._config.input_control.max_action_timeout_seconds) if self._config else 30.0,
                dry_run=dry_run,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def stop(self) -> InputActionResult:
        return self._executor.stop_active()
