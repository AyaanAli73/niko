"""Factory and policy-mapping helpers for creating a shared InputExecutor."""

from __future__ import annotations

import logging
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
from jarvis_lite.tools.input_control.emergency_stop import EmergencyStopController
from jarvis_lite.tools.input_control.executor import InputExecutor
from jarvis_lite.tools.input_control.keyboard import KeyboardController
from jarvis_lite.tools.input_control.mouse import MouseController
from jarvis_lite.tools.input_control.target_guard import InputTargetGuard
from jarvis_lite.tools.window_management.discovery import WindowDiscoveryService
from jarvis_lite.tools.window_management.monitors import MonitorDiscoveryService
from jarvis_lite.tools.window_management.resolver import WindowTargetResolver


def create_default_input_executor(
    *,
    config: JarvisConfig | None = None,
    app_registry: ApplicationRegistry | None = None,
    preferred_browser: str = "google_chrome",
    selection_ttl_seconds: float = 45.0,
    logger: logging.Logger | None = None,
) -> InputExecutor:
    """Create a wired InputExecutor sharing monitors, window resolver, and emergency stop."""
    reg = app_registry or ApplicationRegistry()
    browser = config.applications.preferred_browser if config is not None else preferred_browser
    sel_ttl = (
        float(config.window_management.selection_timeout_seconds)
        if config is not None
        else selection_ttl_seconds
    )
    app_resolver = ApplicationResolver(reg, preferred_browser=browser)
    monitors = MonitorDiscoveryService()
    discovery = WindowDiscoveryService(
        app_registry=reg,
        monitor_service=monitors,
        selection_ttl_seconds=sel_ttl,
    )
    win_resolver = WindowTargetResolver(discovery=discovery, app_resolver=app_resolver)
    guard = InputTargetGuard(window_resolver=win_resolver)

    if config is not None:
        ic = config.input_control
        estop = EmergencyStopController(
            hotkey_spec=ic.emergency_stop_hotkey,
            enabled=ic.emergency_stop_enabled,
            corner_failsafe_enabled=ic.mouse_corner_failsafe_enabled,
        )
    else:
        estop = EmergencyStopController()

    return InputExecutor(
        mouse_controller=MouseController(monitors=monitors, target_guard=guard, emergency_stop=estop),
        keyboard_controller=KeyboardController(monitors=monitors, target_guard=guard, emergency_stop=estop),
        emergency_stop=estop,
        logger=logger,
    )


def policy_kwargs_from_config(config: JarvisConfig | None) -> dict[str, Any]:
    """Extract runtime policy keyword arguments for `InputExecutor.execute(...)`."""
    if config is None:
        return {}
    ic = config.input_control
    return {
        "automation_enabled": config.automation.enabled,
        "keyboard_mouse_enabled": config.automation.keyboard_mouse_enabled,
        "input_section_enabled": ic.enabled,
        "mouse_enabled": ic.mouse_enabled,
        "keyboard_enabled": ic.keyboard_enabled,
        "unicode_typing_enabled": ic.unicode_typing_enabled,
        "require_verified_target": ic.require_verified_target,
        "require_foreground_for_keyboard": ic.require_foreground_for_keyboard,
        "max_text_length": ic.max_text_length,
        "max_click_count": ic.max_click_count,
        "max_key_repeat_count": ic.max_key_repeat_count,
        "typing_delay_ms": ic.typing_delay_ms,
        "failsafe_enabled": ic.mouse_corner_failsafe_enabled,
        "allow_cross_window_drag": ic.allow_cross_window_drag,
        "allow_protected_targets": ic.allow_protected_targets,
        "allow_terminal_typing": ic.allow_terminal_typing,
        "arm_emergency_hotkey": ic.emergency_stop_enabled,
    }
