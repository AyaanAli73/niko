"""Public mouse automation facade (`mouse`) reusable across CLI, voice, AI, and UI."""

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
    CoordinateSpace,
    InputActionRequest,
    InputActionResult,
    InputOperation,
    MouseButton,
)


class MouseToolService:
    """Facade exposing position, move, move_relative, click, double_click, scroll, drag, and stop."""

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

    def position(
        self,
        *,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        return self._run(
            InputActionRequest(
                operation=InputOperation.MOUSE_POSITION,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def move(
        self,
        x: int,
        y: int,
        *,
        target: str | None = None,
        coordinate_space: CoordinateSpace = CoordinateSpace.DESKTOP_ABSOLUTE,
        duration_seconds: float | None = None,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        dur = (
            duration_seconds
            if duration_seconds is not None
            else (float(self._config.input_control.movement_duration_seconds) if self._config else 0.2)
        )
        return self._run(
            InputActionRequest(
                operation=InputOperation.MOUSE_MOVE,
                target=target,
                coordinate_space=coordinate_space,
                arguments={"x": int(x), "y": int(y)},
                duration_seconds=float(dur),
                timeout_seconds=float(self._config.input_control.action_timeout_seconds) if self._config else 10.0,
                dry_run=dry_run,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def move_relative(
        self,
        dx: int,
        dy: int,
        *,
        duration_seconds: float | None = None,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        dur = (
            duration_seconds
            if duration_seconds is not None
            else (float(self._config.input_control.movement_duration_seconds) if self._config else 0.2)
        )
        return self._run(
            InputActionRequest(
                operation=InputOperation.MOUSE_MOVE_RELATIVE,
                coordinate_space=CoordinateSpace.RELATIVE,
                arguments={"dx": int(dx), "dy": int(dy)},
                duration_seconds=float(dur),
                timeout_seconds=float(self._config.input_control.action_timeout_seconds) if self._config else 10.0,
                dry_run=dry_run,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def click(
        self,
        *,
        button: MouseButton | str = MouseButton.LEFT,
        x: int | None = None,
        y: int | None = None,
        target: str | None = None,
        coordinate_space: CoordinateSpace = CoordinateSpace.DESKTOP_ABSOLUTE,
        count: int = 1,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        btn = button if isinstance(button, MouseButton) else MouseButton(str(button).upper())
        args: dict[str, object] = {"button": btn, "count": int(count)}
        if x is not None and y is not None:
            args["x"] = int(x)
            args["y"] = int(y)
        return self._run(
            InputActionRequest(
                operation=InputOperation.MOUSE_CLICK,
                target=target,
                coordinate_space=coordinate_space,
                arguments=args,
                timeout_seconds=float(self._config.input_control.action_timeout_seconds) if self._config else 10.0,
                dry_run=dry_run,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def double_click(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        target: str | None = None,
        coordinate_space: CoordinateSpace = CoordinateSpace.DESKTOP_ABSOLUTE,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        args: dict[str, object] = {"button": MouseButton.LEFT, "count": 2}
        if x is not None and y is not None:
            args["x"] = int(x)
            args["y"] = int(y)
        return self._run(
            InputActionRequest(
                operation=InputOperation.MOUSE_DOUBLE_CLICK,
                target=target,
                coordinate_space=coordinate_space,
                arguments=args,
                timeout_seconds=float(self._config.input_control.action_timeout_seconds) if self._config else 10.0,
                dry_run=dry_run,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def scroll(
        self,
        direction: str = "down",
        steps: int = 3,
        *,
        target: str | None = None,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        return self._run(
            InputActionRequest(
                operation=InputOperation.MOUSE_SCROLL,
                target=target,
                arguments={"direction": direction, "steps": int(steps)},
                timeout_seconds=float(self._config.input_control.action_timeout_seconds) if self._config else 10.0,
                dry_run=dry_run,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def drag(
        self,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        *,
        duration_seconds: float = 0.3,
        dry_run: bool = False,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
        cancellation_token: threading.Event | None = None,
    ) -> InputActionResult:
        return self._run(
            InputActionRequest(
                operation=InputOperation.MOUSE_DRAG,
                arguments={
                    "start_x": int(start_x),
                    "start_y": int(start_y),
                    "end_x": int(end_x),
                    "end_y": int(end_y),
                },
                duration_seconds=float(duration_seconds),
                timeout_seconds=float(self._config.input_control.action_timeout_seconds) if self._config else 10.0,
                dry_run=dry_run,
                session_id=session_id,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
        )

    def stop(self) -> InputActionResult:
        return self._executor.stop_active()
