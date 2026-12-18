"""Bounded, lazy application discovery with TTL in-memory caching."""

from __future__ import annotations

import platform
import time
from collections.abc import Callable

from jarvis_lite.tools.application_registry.errors import ExecutableValidationError
from jarvis_lite.tools.application_registry.models import (
    ApplicationDefinition,
    ApplicationDiscoveryResult,
    DiscoveryAvailability,
    LaunchMethod,
)
from jarvis_lite.tools.application_registry.validation import (
    is_safe_env_expanded_path,
    validate_executable_target,
)
from jarvis_lite.tools.application_registry.windows.registry_reader import (
    read_app_paths_executable,
)


class ApplicationDiscoverer:
    """Discovers installed supported applications via approved bounded strategies."""

    def __init__(
        self,
        *,
        registry_reader: Callable[[str], str | None] = read_app_paths_executable,
        cache_enabled: bool = True,
        cache_ttl_seconds: int = 300,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._registry_reader = registry_reader
        self._cache_enabled = cache_enabled
        self._cache_ttl = max(0, cache_ttl_seconds)
        self._clock = clock_fn
        self._cache: dict[str, tuple[float, ApplicationDiscoveryResult]] = {}

    def clear_cache(self) -> None:
        self._cache.clear()

    def discover(
        self,
        definition: ApplicationDefinition,
        *,
        force_refresh: bool = False,
        configured_path: str | None = None,
    ) -> ApplicationDiscoveryResult:
        """Discover installation state for a single ApplicationDefinition."""
        if not definition.enabled:
            return ApplicationDiscoveryResult(
                app_id=definition.app_id,
                availability=DiscoveryAvailability.DISABLED,
                expected_process_names=definition.expected_process_names,
                discovery_source="definition_disabled",
            )

        if platform.system() not in definition.supported_platforms:
            return ApplicationDiscoveryResult(
                app_id=definition.app_id,
                availability=DiscoveryAvailability.UNSUPPORTED,
                expected_process_names=definition.expected_process_names,
                discovery_source="platform_check",
                warnings=(f"Not supported on {platform.system()}.",),
            )

        now = self._clock()
        if self._cache_enabled and not force_refresh and configured_path is None:
            cached = self._cache.get(definition.app_id)
            if cached is not None and (now - cached[0]) <= self._cache_ttl:
                return cached[1]

        result = self._run_discovery_strategies(definition, configured_path=configured_path)
        if self._cache_enabled and configured_path is None:
            self._cache[definition.app_id] = (now, result)
        return result

    def _run_discovery_strategies(
        self,
        definition: ApplicationDefinition,
        *,
        configured_path: str | None,
    ) -> ApplicationDiscoveryResult:
        warnings: list[str] = []
        launch_method = definition.approved_launch_methods[0]

        # Strategy 1: Explicit validated local path (if provided)
        if configured_path:
            try:
                validated = validate_executable_target(configured_path, definition)
                return ApplicationDiscoveryResult(
                    app_id=definition.app_id,
                    availability=DiscoveryAvailability.AVAILABLE,
                    launch_method=launch_method,
                    executable_path=str(validated),
                    discovery_source="local_config",
                    expected_process_names=definition.expected_process_names,
                    verification_status="validated",
                )
            except ExecutableValidationError as exc:
                return ApplicationDiscoveryResult(
                    app_id=definition.app_id,
                    availability=DiscoveryAvailability.INVALID_TARGET,
                    discovery_source="local_config",
                    expected_process_names=definition.expected_process_names,
                    verification_status="rejected",
                    warnings=(str(exc),),
                )

        # Strategy 2: Known Windows App Paths Registry entries
        for key_name in definition.app_paths_keys:
            reg_path = self._registry_reader(key_name)
            if reg_path:
                try:
                    validated = validate_executable_target(reg_path, definition)
                    return ApplicationDiscoveryResult(
                        app_id=definition.app_id,
                        availability=DiscoveryAvailability.AVAILABLE,
                        launch_method=launch_method,
                        executable_path=str(validated),
                        discovery_source="windows_app_paths_registry",
                        expected_process_names=definition.expected_process_names,
                        verification_status="validated",
                    )
                except ExecutableValidationError as exc:
                    warnings.append(f"Registry App Paths entry rejected: {exc}")

        # Strategy 3: Known candidate installation locations
        for template in definition.candidate_paths:
            expanded = is_safe_env_expanded_path(template)
            if not expanded:
                continue
            try:
                validated = validate_executable_target(expanded, definition)
                return ApplicationDiscoveryResult(
                    app_id=definition.app_id,
                    availability=DiscoveryAvailability.AVAILABLE,
                    launch_method=launch_method,
                    executable_path=str(validated),
                    discovery_source="known_install_path",
                    expected_process_names=definition.expected_process_names,
                    verification_status="validated",
                    warnings=tuple(warnings),
                )
            except ExecutableValidationError:
                continue

        # Strategy 4: Packaged AUMID if explicitly registered
        if (
            LaunchMethod.PACKAGED_APP_ACTIVATION in definition.approved_launch_methods
            and definition.packaged_aumid
        ):
            return ApplicationDiscoveryResult(
                app_id=definition.app_id,
                availability=DiscoveryAvailability.AVAILABLE,
                launch_method=LaunchMethod.PACKAGED_APP_ACTIVATION,
                packaged_app_id=definition.packaged_aumid,
                discovery_source="packaged_aumid",
                expected_process_names=definition.expected_process_names,
                verification_status="registered_aumid",
                warnings=tuple(warnings),
            )

        return ApplicationDiscoveryResult(
            app_id=definition.app_id,
            availability=DiscoveryAvailability.NOT_INSTALLED,
            discovery_source="bounded_search",
            expected_process_names=definition.expected_process_names,
            verification_status="not_found",
            warnings=tuple(warnings),
        )
