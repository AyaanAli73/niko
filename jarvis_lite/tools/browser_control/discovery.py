"""Installed Windows browser and Playwright runtime discovery (no recursive scanning)."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any

from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
from jarvis_lite.tools.browser_control.models import BrowserBackendInfo

_CHANNEL_BY_APP_ID = {
    "google_chrome": ("chrome", "Google Chrome"),
    "microsoft_edge": ("msedge", "Microsoft Edge"),
}

_REQUESTED_TO_APP_ID = {
    "chrome": "google_chrome",
    "google_chrome": "google_chrome",
    "google chrome": "google_chrome",
    "edge": "microsoft_edge",
    "msedge": "microsoft_edge",
    "microsoft_edge": "microsoft_edge",
    "microsoft edge": "microsoft_edge",
}


def is_playwright_available() -> tuple[bool, str | None]:
    """Return whether playwright and greenlet are importable in the current environment."""
    try:
        pw_spec = importlib.util.find_spec("playwright")
        pw_sync_spec = importlib.util.find_spec("playwright.sync_api") if pw_spec else None
        gl_spec = importlib.util.find_spec("greenlet")
    except ModuleNotFoundError:
        return False, "Playwright package is not installed in the active Python environment."
    if pw_spec is None or pw_sync_spec is None or gl_spec is None:
        return False, "Playwright or greenlet runtime is missing in the active Python environment."
    return True, None


def _validate_executable_candidate(path_str: str | None) -> str | None:
    if not path_str:
        return None
    p = Path(path_str)
    if p.is_file():
        return str(p)
    return None


def discover_browser_backends(
    *,
    preferred_browser: str = "chrome",
    allow_edge_fallback: bool = True,
    app_registry: ApplicationRegistry | None = None,
) -> list[BrowserBackendInfo]:
    """Discover supported installed Windows browsers via Phase 2.1 ApplicationRegistry."""
    reg = app_registry or ApplicationRegistry()
    resolver = reg if hasattr(reg, "find") else ApplicationResolver(reg)
    pw_ok, pw_reason = is_playwright_available()

    pref_key = str(preferred_browser or "chrome").strip().lower()
    if pref_key == "auto":
        order = ["google_chrome", "microsoft_edge"]
    else:
        first_id = _REQUESTED_TO_APP_ID.get(pref_key, "google_chrome")
        second_id = "microsoft_edge" if first_id == "google_chrome" else "google_chrome"
        order = [first_id]
        if allow_edge_fallback or second_id == "google_chrome":
            order.append(second_id)

    results: list[BrowserBackendInfo] = []
    seen: set[str] = set()
    for app_id in order:
        if app_id in seen:
            continue
        seen.add(app_id)
        if app_id == "microsoft_edge" and pref_key != "auto" and _REQUESTED_TO_APP_ID.get(pref_key) != "microsoft_edge" and not allow_edge_fallback:
            continue

        channel, default_name = _CHANNEL_BY_APP_ID[app_id]
        warnings: list[str] = []
        resolution = resolver.find(app_id) if hasattr(resolver, "find") else resolver.resolve(app_id)
        exe_path = _validate_executable_candidate(
            resolution.discovery.executable_path if resolution.discovery else None
        )
        source = (
            resolution.discovery.discovery_source
            if resolution.discovery and resolution.discovery.discovery_source
            else "application_registry"
        )
        available = bool(resolution.found and exe_path and os.path.isfile(exe_path))
        if not available:
            warnings.append(f"{default_name} executable not found on this machine.")
        if not pw_ok and pw_reason:
            warnings.append(pw_reason)

        results.append(
            BrowserBackendInfo(
                browser_id=app_id,
                display_name=resolution.definition.display_name if resolution.definition else default_name,
                channel=channel,
                executable_path=exe_path,
                available=available,
                managed_supported=bool(available and pw_ok),
                discovery_source=source,
                warnings=tuple(warnings),
            )
        )

    return results


def select_managed_backend(
    *,
    requested_browser: str | None = None,
    preferred_browser: str = "chrome",
    allow_edge_fallback: bool = True,
    app_registry: ApplicationRegistry | None = None,
) -> tuple[BrowserBackendInfo | None, str | None, str | None]:
    """Select the highest-priority available managed browser backend or return error details."""
    pw_ok, pw_reason = is_playwright_available()
    if not pw_ok:
        return None, "BROWSER_PLAYWRIGHT_MISSING", pw_reason

    target = requested_browser.strip().lower() if requested_browser else None
    if target and target != "auto":
        req_app_id = _REQUESTED_TO_APP_ID.get(target)
        if not req_app_id:
            return (
                None,
                "BROWSER_UNSUPPORTED_CHANNEL",
                f"Browser '{requested_browser}' is unsupported for Playwright managed mode (supported: chrome, edge).",
            )
        backends = discover_browser_backends(
            preferred_browser=target,
            allow_edge_fallback=False,
            app_registry=app_registry,
        )
        match = next((b for b in backends if b.browser_id == req_app_id), None)
        if not match or not match.available:
            return (
                None,
                "BROWSER_NOT_FOUND",
                f"Requested browser '{requested_browser}' is not installed or could not be verified.",
            )
        return match, None, None

    backends = discover_browser_backends(
        preferred_browser=preferred_browser,
        allow_edge_fallback=allow_edge_fallback,
        app_registry=app_registry,
    )
    for item in backends:
        if item.managed_supported:
            return item, None, None

    return (
        None,
        "BROWSER_NOT_FOUND",
        "No supported installed browser (Google Chrome or Microsoft Edge) was found for Playwright automation.",
    )


def summarize_discovered_backends(backends: list[BrowserBackendInfo]) -> list[dict[str, Any]]:
    return [b.to_dict() for b in backends]
