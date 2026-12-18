"""Central JarvisApplication lifecycle orchestrator."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from jarvis_lite.agent.controller import AgentController
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.handlers import register_builtin_commands
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.commands.service import CommandService
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.schema import EffectiveConfigSnapshot
from jarvis_lite.core.lifecycle import LifecycleState
from jarvis_lite.core.logging_setup import LOGGER_NAMESPACE, setup_logging
from jarvis_lite.session.manager import SessionManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry


class JarvisApplication:
    """Initializes foundation services, session, registry, and CommandService."""

    def __init__(
        self,
        *,
        project_root: Path | None = None,
        config_manager: ConfigurationManager | None = None,
        enable_console_logging: bool = False,
    ) -> None:
        self._project_root = (project_root or resolve_project_root()).resolve()
        self._config_manager = config_manager or ConfigurationManager(project_root=self._project_root)
        self._enable_console_logging = enable_console_logging
        self._state = LifecycleState.CREATED
        self._snapshot: EffectiveConfigSnapshot | None = None
        self._session_manager: SessionManager | None = None
        self._registry = CommandRegistry()
        self._tool_registry = ToolRegistry()
        self._tool_executor: ToolExecutor | None = None
        self._brain_router: BrainRouter | None = None
        self._agent_controller: AgentController | None = None
        self._command_service: CommandService | None = None
        self._logger = logging.getLogger(LOGGER_NAMESPACE)

    @property
    def state(self) -> LifecycleState:
        return self._state

    @property
    def snapshot(self) -> EffectiveConfigSnapshot:
        if self._snapshot is None:
            raise RuntimeError("Application has not been initialized.")
        return self._snapshot

    @property
    def session_manager(self) -> SessionManager:
        if self._session_manager is None:
            raise RuntimeError("Application has not been initialized.")
        return self._session_manager

    @property
    def registry(self) -> CommandRegistry:
        return self._registry

    @property
    def tool_registry(self) -> ToolRegistry:
        return self._tool_registry

    @property
    def tool_executor(self) -> ToolExecutor:
        if self._tool_executor is None:
            raise RuntimeError("Application has not been initialized.")
        return self._tool_executor

    @property
    def brain_router(self) -> BrainRouter:
        if self._brain_router is None:
            raise RuntimeError("Application has not been initialized.")
        return self._brain_router

    @property
    def agent_controller(self) -> AgentController:
        if self._agent_controller is None:
            raise RuntimeError("Application has not been initialized.")
        return self._agent_controller

    @property
    def command_service(self) -> CommandService:
        if self._command_service is None:
            raise RuntimeError("Application has not been initialized.")
        return self._command_service

    def initialize(self, *, runtime_overrides: dict[str, Any] | None = None) -> EffectiveConfigSnapshot:
        """Initialize configuration, logging, session, and command registry."""
        self._state = LifecycleState.INITIALIZING
        try:
            snapshot = self._config_manager.load(runtime_overrides=runtime_overrides)
            self._snapshot = snapshot

            cfg = snapshot.config
            # Keep terminal stdout clean in shell/JSON modes unless console logging is requested
            log_cfg = cfg.logging
            if not self._enable_console_logging and log_cfg.console_enabled:
                from dataclasses import replace

                log_cfg = replace(log_cfg, console_enabled=False)

            paths = self._config_manager.get_paths()
            setup_logging(log_cfg, logs_dir=paths.logs_dir if log_cfg.enabled else None)

            self._session_manager = SessionManager(language=cfg.application.language)
            if not self._registry.list_commands():
                register_builtin_commands(self._registry)
            if not self._tool_registry.list_tools():
                register_builtin_tools(self._tool_registry, finalize=True)
            self._tool_executor = ToolExecutor(self._tool_registry)
            self._agent_controller = AgentController(
                config=cfg,
                tool_executor=self._tool_executor,
            )
            self._brain_router = BrainRouter(
                tool_registry=self._tool_registry,
                command_registry=self._registry,
                config=cfg,
                project_root=paths.project_root,
                effective_profile=snapshot.effective_profile,
                logger=self._logger,
            )

            self._command_service = CommandService(
                registry=self._registry,
                config_manager=self._config_manager,
                session_manager=self._session_manager,
                logger=self._logger,
                suggestion_limit=cfg.shell.suggestion_limit,
                max_input_length=cfg.shell.max_input_length,
                brain_router=self._brain_router,
                initial_services={
                    "config_manager": self._config_manager,
                    "tool_registry": self._tool_registry,
                    "tool_executor": self._tool_executor,
                    "brain_router": self._brain_router,
                    "agent_controller": self._agent_controller,
                },
            )
            self._state = LifecycleState.READY
            self._logger.info(
                "application_ready session=%s profile=%s",
                self._session_manager.session_id,
                snapshot.effective_profile,
            )
            return snapshot
        except Exception:
            self._state = LifecycleState.FAILED
            raise

    def mark_running(self) -> None:
        self._state = LifecycleState.RUNNING

    def shutdown(self) -> None:
        """Cleanly close owned browser resources, session, and flush/close log handlers."""
        if self._state in {LifecycleState.STOPPING, LifecycleState.STOPPED}:
            return
        self._state = LifecycleState.STOPPING
        if self._agent_controller is not None:
            try:
                self._agent_controller.shutdown()
            except Exception:  # noqa: BLE001
                pass
        if self._tool_executor is not None:
            self._tool_executor.cancel_active_operation()
        if self._brain_router is not None:
            sp = getattr(self._brain_router, "_structured_planner", None)
            if sp is not None and hasattr(sp, "authorization_manager") and self._session_manager is not None:
                try:
                    sp.authorization_manager.clear_session(self._session_manager.session_id)
                except Exception:  # noqa: BLE001
                    pass
            planner = getattr(self._brain_router, "planner_provider", None)
            if planner is not None and hasattr(planner, "shutdown"):
                try:
                    planner.shutdown()
                except Exception:  # noqa: BLE001
                    pass
        if self._command_service is not None:
            search_svc = self._command_service._services.get("search")
            if search_svc is not None and hasattr(search_svc, "clear_session_state"):
                try:
                    search_svc.clear_session_state()
                except Exception:  # noqa: BLE001
                    pass
            browser_svc = self._command_service._services.get("browser")
            if browser_svc is not None and hasattr(browser_svc, "close_owned_resources"):
                try:
                    browser_svc.close_owned_resources()
                except Exception:  # noqa: BLE001
                    pass
            files_svc = self._command_service._services.get("files")
            if files_svc is not None and hasattr(files_svc, "clear_search_context"):
                try:
                    files_svc.clear_search_context()
                except Exception:  # noqa: BLE001
                    pass
            docs_svc = self._command_service._services.get("documents")
            if docs_svc is not None and hasattr(docs_svc, "clear_context"):
                try:
                    docs_svc.clear_context()
                except Exception:  # noqa: BLE001
                    pass
            wf_svc = self._command_service._services.get("workflows")
            if wf_svc is not None and hasattr(wf_svc, "clear_session_state"):
                try:
                    wf_svc.clear_session_state()
                except Exception:  # noqa: BLE001
                    pass
            voice_svc = self._command_service._services.get("voice_capture")
            if voice_svc is not None and hasattr(voice_svc, "shutdown"):
                try:
                    voice_svc.shutdown()
                except Exception:  # noqa: BLE001
                    pass
            stt_svc = self._command_service._services.get("speech_recognition")
            if stt_svc is not None and hasattr(stt_svc, "shutdown"):
                try:
                    stt_svc.shutdown()
                except Exception:  # noqa: BLE001
                    pass
            wake_ctrl = self._command_service._services.get("wakeword_controller")
            if wake_ctrl is not None and hasattr(wake_ctrl, "disable_wake_listening"):
                try:
                    wake_ctrl.disable_wake_listening()
                except Exception:  # noqa: BLE001
                    pass
            tts_svc = self._command_service._services.get("voice_tts")
            if tts_svc is not None and hasattr(tts_svc, "shutdown"):
                try:
                    tts_svc.shutdown()
                except Exception:  # noqa: BLE001
                    pass
            vision_svc = self._command_service._services.get("vision_observer")
            if vision_svc is not None and hasattr(vision_svc, "shutdown"):
                try:
                    vision_svc.shutdown()
                except Exception:  # noqa: BLE001
                    pass
        if self._session_manager is not None:
            self._logger.info(
                "application_shutdown session=%s total_commands=%s",
                self._session_manager.session_id,
                self._session_manager.state.total_commands,
            )
            self._session_manager.close()
        for handler in list(self._logger.handlers):
            try:
                handler.flush()
                handler.close()
            except OSError:
                pass
            self._logger.removeHandler(handler)
        self._state = LifecycleState.STOPPED
