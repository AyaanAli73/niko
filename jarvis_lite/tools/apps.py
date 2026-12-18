"""Public application tool interface (`apps`) reusable by CLI, voice, AI, and UI."""

from __future__ import annotations

import logging
import threading
from typing import Any

from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.tools.application_registry.discovery import ApplicationDiscoverer
from jarvis_lite.tools.application_registry.launcher import ApplicationLauncher
from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
    ApplicationDiscoveryResult,
    ApplicationLaunchRequest,
    ApplicationLaunchResult,
    ExistingInstancePolicy,
)
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import (
    ApplicationResolution,
    ApplicationResolver,
)
from jarvis_lite.tools.application_registry.verification import LaunchVerifier


class ApplicationToolService:
    """Facade exposing apps.list_supported, list_available, find, status, and open."""

    def __init__(
        self,
        *,
        registry: ApplicationRegistry | None = None,
        preferred_browser: str = "google_chrome",
        cache_enabled: bool = True,
        cache_ttl_seconds: int = 300,
        verifier: LaunchVerifier | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._discoverer = ApplicationDiscoverer(
            cache_enabled=cache_enabled,
            cache_ttl_seconds=cache_ttl_seconds,
        )
        self._registry = registry or ApplicationRegistry(discoverer=self._discoverer)
        self._resolver = ApplicationResolver(
            self._registry, preferred_browser=preferred_browser
        )
        self._verifier = verifier or LaunchVerifier()
        self._launcher = ApplicationLauncher(
            resolver=self._resolver,
            verifier=self._verifier,
            logger=logger,
        )

    @property
    def registry(self) -> ApplicationRegistry:
        return self._registry

    def list_supported(
        self, *, category: str | None = None
    ) -> list[ApplicationDefinition]:
        if category:
            try:
                cat = ApplicationCategory(category.strip().upper())
                return self._registry.list_by_category(cat)
            except ValueError:
                return []
        return self._registry.get_supported_applications()

    def list_available(
        self, *, force_refresh: bool = False
    ) -> list[tuple[ApplicationDefinition, ApplicationDiscoveryResult]]:
        return self._registry.get_available_applications(force_refresh=force_refresh)

    def find(
        self, alias: str, *, force_refresh: bool = False
    ) -> ApplicationResolution:
        return self._resolver.resolve(alias, force_refresh=force_refresh)

    def status(self, alias: str, *, force_refresh: bool = False) -> dict[str, Any]:
        res = self._resolver.resolve(alias, force_refresh=force_refresh)
        if not res.found or res.definition is None or res.discovery is None:
            return {
                "found": False,
                "error_code": res.error_code,
                "message": res.message,
                "suggestions": list(res.suggestions),
            }
        procs, windows = self._verifier.observe_existing(
            res.definition, executable_path=res.discovery.executable_path
        )
        return {
            "found": True,
            "app_id": res.definition.app_id,
            "display_name": res.definition.display_name,
            "availability": res.discovery.availability.value,
            "discovery_source": res.discovery.discovery_source,
            "launch_method": res.discovery.launch_method.value if res.discovery.launch_method else None,
            "running": len(procs) > 0,
            "running_pids": [p.pid for p in procs],
            "visible_window_count": len(windows),
            "warnings": list(res.discovery.warnings),
        }

    def open(
        self,
        alias: str,
        *,
        dry_run: bool = False,
        cancellation_token: threading.Event | None = None,
        config_manager: Any = None,
        session_id: str = "",
        input_source: str = "CLI_INTERACTIVE",
    ) -> ApplicationLaunchResult:
        automation_enabled = True
        app_launch_enabled = True
        apps_enabled = True
        timeout_sec = 10.0
        interval_ms = 300
        verify_window = True
        policy = ExistingInstancePolicy.REUSE_OR_REPORT_EXISTING
        language = "english"
        addr = "sir"
        budget_mgr: ResourceBudgetManager | None = None

        if config_manager is not None:
            cfg = config_manager.get_config()
            automation_enabled = cfg.automation.enabled
            app_launch_enabled = cfg.automation.application_launch_enabled
            apps_enabled = cfg.applications.enabled
            timeout_sec = float(cfg.applications.launch_timeout_seconds)
            interval_ms = int(cfg.applications.verification_interval_ms)
            verify_window = bool(cfg.applications.verify_window_when_available)
            policy = ExistingInstancePolicy(cfg.applications.existing_instance_policy)
            language = cfg.application.language
            addr = cfg.voice.address_user_as or "sir"
            budget_mgr = ResourceBudgetManager(cfg.performance)

        req = ApplicationLaunchRequest(
            app_id_or_alias=alias,
            session_id=session_id,
            dry_run=dry_run,
            launch_policy=policy,
            timeout_seconds=timeout_sec,
            input_source=input_source,
            cancellation_token=cancellation_token,
        )
        return self._launcher.open_application(
            req,
            automation_enabled=automation_enabled,
            application_launch_enabled=app_launch_enabled,
            applications_enabled=apps_enabled,
            verify_window_when_available=verify_window,
            verification_interval_ms=interval_ms,
            resource_budget_manager=budget_mgr,
            language=language,
            address_user_as=addr,
        )
