"""Multi-dimensional tool capability and availability evaluator (read-only)."""

from __future__ import annotations

import importlib.util
import platform
from dataclasses import asdict, dataclass
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.contracts import ToolDefinition


@dataclass(frozen=True)
class ToolAvailabilityStatus:
    """Separates implementation, enablement, platform, dependencies, and operational state."""

    implemented: bool
    enabled: bool
    supported_platform: bool
    dependencies_ready: bool
    hardware_ready: bool
    operational: bool
    state_label: str  # ENABLED, DISABLED, DEPENDENCY_MISSING, HARDWARE_UNSUPPORTED, PLATFORM_UNSUPPORTED, TEMPORARILY_UNAVAILABLE, NOT_IMPLEMENTED
    reason: str
    error_code: str | None = None
    remediation: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read_config_flag(config: JarvisConfig, path: tuple[str, ...]) -> Any:
    obj: Any = config
    for part in path:
        if not hasattr(obj, part):
            return None
        obj = getattr(obj, part)
    return obj


def _has_module(root_mod: str, full_mod: str | None = None) -> bool:
    try:
        if importlib.util.find_spec(root_mod) is None:
            return False
        if full_mod:
            return importlib.util.find_spec(full_mod) is not None
        return True
    except ModuleNotFoundError:
        return False


def evaluate_tool_availability(
    definition: ToolDefinition,
    config: JarvisConfig | None,
) -> ToolAvailabilityStatus:
    """Evaluate tool availability without executing state-changing operations."""
    if not definition.enabled:
        return ToolAvailabilityStatus(
            implemented=False,
            enabled=False,
            supported_platform=True,
            dependencies_ready=False,
            hardware_ready=False,
            operational=False,
            state_label="NOT_IMPLEMENTED",
            reason=f"Tool '{definition.tool_id}' is not enabled or implemented.",
            error_code="NOT_IMPLEMENTED",
        )

    req = definition.required_capabilities
    is_win = platform.system() == "Windows"
    if req.windows_only and not is_win:
        return ToolAvailabilityStatus(
            implemented=True,
            enabled=True,
            supported_platform=False,
            dependencies_ready=True,
            hardware_ready=False,
            operational=False,
            state_label="PLATFORM_UNSUPPORTED",
            reason=f"Tool '{definition.tool_id}' requires Windows.",
            error_code="UNSUPPORTED_PLATFORM",
        )

    if config is not None:
        if req.automation_master_required and not config.automation.enabled:
            return ToolAvailabilityStatus(
                implemented=True,
                enabled=False,
                supported_platform=True,
                dependencies_ready=True,
                hardware_ready=True,
                operational=False,
                state_label="DISABLED",
                reason="Master automation flag '[automation].enabled' is disabled in configuration.",
                error_code="FEATURE_DISABLED",
            )
        if req.config_flag_path:
            flag_val = _read_config_flag(config, req.config_flag_path)
            if flag_val is False:
                dotted = ".".join(req.config_flag_path)
                return ToolAvailabilityStatus(
                    implemented=True,
                    enabled=False,
                    supported_platform=True,
                    dependencies_ready=True,
                    hardware_ready=True,
                    operational=False,
                    state_label="DISABLED",
                    reason=f"Tool '{definition.tool_id}' is disabled by configuration ('{dotted} = false').",
                    error_code="FEATURE_DISABLED",
                )
        if req.requires_power_permission:
            if not config.power.enabled or not bool(getattr(config.power, req.requires_power_permission, False)):
                return ToolAvailabilityStatus(
                    implemented=True,
                    enabled=False,
                    supported_platform=True,
                    dependencies_ready=True,
                    hardware_ready=True,
                    operational=False,
                    state_label="DISABLED",
                    reason=f"Restricted power action '{definition.tool_id}' is disabled by default security policy.",
                    error_code="FEATURE_DISABLED",
                )

    if req.requires_pycaw and not (_has_module("pycaw") and _has_module("comtypes")):
        return ToolAvailabilityStatus(
            implemented=True,
            enabled=True,
            supported_platform=True,
            dependencies_ready=False,
            hardware_ready=False,
            operational=False,
            state_label="DEPENDENCY_MISSING",
            reason="Required audio packages ('pycaw', 'comtypes') are not installed.",
            error_code="DEPENDENCY_MISSING",
            remediation="Install runtime dependencies: pip install -r requirements/base.txt",
        )

    if req.requires_playwright and not (_has_module("playwright") and _has_module("greenlet")):
        return ToolAvailabilityStatus(
            implemented=True,
            enabled=True,
            supported_platform=True,
            dependencies_ready=False,
            hardware_ready=False,
            operational=False,
            state_label="DEPENDENCY_MISSING",
            reason="Required browser automation packages ('playwright', 'greenlet') are not installed.",
            error_code="BROWSER_PLAYWRIGHT_MISSING",
            remediation="Install runtime dependencies: pip install -r requirements/base.txt",
        )

    return ToolAvailabilityStatus(
        implemented=True,
        enabled=True,
        supported_platform=True,
        dependencies_ready=True,
        hardware_ready=True,
        operational=True,
        state_label="ENABLED",
        reason="Tool is implemented, enabled, and ready for runtime checks.",
    )
