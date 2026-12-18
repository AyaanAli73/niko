"""Public window management facade (`windows`) reusable across CLI, voice, AI, and UI."""

from __future__ import annotations

import logging
import threading
from typing import Any

from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
from jarvis_lite.tools.window_management.confirmation import (
    ConfirmationManager,
    PendingConfirmation,
)
from jarvis_lite.tools.window_management.controller import WindowController
from jarvis_lite.tools.window_management.discovery import WindowDiscoveryService
from jarvis_lite.tools.window_management.models import (
    MonitorInfo,
    PlacementPreset,
    WindowActionRequest,
    WindowActionResult,
    WindowInfo,
    WindowOperation,
)
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.window_management.resolver import WindowTargetResolver


class WindowToolService:
    """Facade exposing list, active, focus, minimize, maximize, restore, move, resize, place, move_to_monitor, close."""

    def __init__(
        self,
        *,
        app_registry: ApplicationRegistry | None = None,
        preferred_browser: str = "google_chrome",
        selection_ttl_seconds: float = 45.0,
        confirmation_ttl_seconds: float = 30.0,
        logger: logging.Logger | None = None,
    ) -> None:
        self._app_registry = app_registry or ApplicationRegistry()
        self._app_resolver = ApplicationResolver(
            self._app_registry, preferred_browser=preferred_browser
        )
        self._monitors = MonitorDiscoveryService()
        self._discovery = WindowDiscoveryService(
            app_registry=self._app_registry,
            monitor_service=self._monitors,
            selection_ttl_seconds=selection_ttl_seconds,
        )
        self._resolver = WindowTargetResolver(
            discovery=self._discovery,
            app_resolver=self._app_resolver,
        )
        self._confirmations = ConfirmationManager(ttl_seconds=confirmation_ttl_seconds)
        self._controller = WindowController(
            resolver=self._resolver,
            monitors=self._monitors,
            confirmations=self._confirmations,
            logger=logger,
        )

    @property
    def confirmations(self) -> ConfirmationManager:
        return self._confirmations

    def list(
        self,
        *,
        app: str | None = None,
        only_minimized: bool = False,
        only_maximized: bool = False,
    ) -> list[WindowInfo]:
        app_id: str | None = None
        if app:
            res = self._app_resolver.resolve(app)
            if not res.found or res.definition is None:
                return []
            app_id = res.definition.app_id
        return self._discovery.enumerate_windows(
            app_id=app_id,
            only_minimized=only_minimized,
            only_maximized=only_maximized,
        )

    def active(self) -> WindowInfo | None:
        return self._discovery.get_foreground_window()

    def list_monitors(self) -> list[MonitorInfo]:
        return self._monitors.list_monitors()

    def _run_action(
        self,
        operation: WindowOperation,
        target: str,
        *,
        arguments: dict[str, Any] | None = None,
        dry_run: bool = False,
        confirmation_reference: str | None = None,
        cancellation_token: threading.Event | None = None,
        config_manager: Any = None,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
    ) -> WindowActionResult:
        automation_enabled = True
        wm_enabled = True
        wm_section_enabled = True
        op_flags: dict[str, bool] = {}
        req_conf = True
        req_id = True
        allow_prot = False
        timeout = 5.0 if operation == WindowOperation.CLOSE else 3.0
        interval_ms = 150
        language = "english"
        addr = "sir"

        if config_manager is not None:
            cfg = config_manager.get_config()
            automation_enabled = cfg.automation.enabled
            wm_enabled = cfg.automation.window_management_enabled
            wm_section_enabled = cfg.window_management.enabled
            op_flags = {
                "focus_enabled": cfg.window_management.focus_enabled,
                "minimize_enabled": cfg.window_management.minimize_enabled,
                "maximize_enabled": cfg.window_management.maximize_enabled,
                "restore_enabled": cfg.window_management.restore_enabled,
                "positioning_enabled": cfg.window_management.positioning_enabled,
                "close_enabled": cfg.window_management.close_enabled,
            }
            req_conf = cfg.window_management.require_close_confirmation
            req_id = cfg.window_management.require_verified_identity
            allow_prot = cfg.window_management.allow_protected_windows
            timeout = float(
                cfg.window_management.close_timeout_seconds
                if operation == WindowOperation.CLOSE
                else cfg.window_management.action_timeout_seconds
            )
            interval_ms = cfg.window_management.verification_interval_ms
            language = cfg.application.language
            addr = cfg.voice.address_user_as or "sir"

        req = WindowActionRequest(
            operation=operation,
            target=target,
            arguments=arguments or {},
            session_id=session_id,
            dry_run=dry_run,
            timeout_seconds=timeout,
            input_source=input_source,
            confirmation_reference=confirmation_reference,
            cancellation_token=cancellation_token,
        )
        return self._controller.execute(
            req,
            automation_enabled=automation_enabled,
            window_management_enabled=wm_enabled,
            wm_section_enabled=wm_section_enabled,
            op_flags=op_flags,
            require_close_confirmation=req_conf,
            require_verified_identity=req_id,
            allow_protected_windows=allow_prot,
            poll_interval_ms=interval_ms,
            language=language,
            address_user_as=addr,
        )

    def focus(self, target: str, **kw: Any) -> WindowActionResult:
        return self._run_action(WindowOperation.FOCUS, target, **kw)

    def minimize(self, target: str, **kw: Any) -> WindowActionResult:
        return self._run_action(WindowOperation.MINIMIZE, target, **kw)

    def maximize(self, target: str, **kw: Any) -> WindowActionResult:
        return self._run_action(WindowOperation.MAXIMIZE, target, **kw)

    def restore(self, target: str, **kw: Any) -> WindowActionResult:
        return self._run_action(WindowOperation.RESTORE, target, **kw)

    def move(self, target: str, x: int, y: int, **kw: Any) -> WindowActionResult:
        return self._run_action(WindowOperation.MOVE, target, arguments={"x": x, "y": y}, **kw)

    def resize(self, target: str, width: int, height: int, **kw: Any) -> WindowActionResult:
        return self._run_action(
            WindowOperation.RESIZE, target, arguments={"width": width, "height": height}, **kw
        )

    def place(self, target: str, preset: PlacementPreset | str, **kw: Any) -> WindowActionResult:
        return self._run_action(
            WindowOperation.PLACE, target, arguments={"preset": preset}, **kw
        )

    def move_to_monitor(self, target: str, monitor: str | int, **kw: Any) -> WindowActionResult:
        return self._run_action(
            WindowOperation.MOVE_TO_MONITOR, target, arguments={"monitor": monitor}, **kw
        )

    def close(self, target: str, confirmation: str | None = None, **kw: Any) -> WindowActionResult:
        return self._run_action(
            WindowOperation.CLOSE, target, confirmation_reference=confirmation, **kw
        )

    def confirm_pending_close(
        self,
        *,
        session_id: str = "",
        config_manager: Any = None,
    ) -> WindowActionResult | None:
        pending: PendingConfirmation | None = self._confirmations.get_active_pending(session_id)
        if pending is None:
            return None
        target = pending.target_reference or pending.app_id or ""
        return self.close(
            target,
            confirmation=pending.confirmation_id,
            session_id=session_id,
            config_manager=config_manager,
        )
