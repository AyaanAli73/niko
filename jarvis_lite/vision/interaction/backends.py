"""Native UIA InvokePattern, Playwright semantic click, and Win32 mouse backends."""

from __future__ import annotations

import ctypes
from typing import Any

from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.targeting.errors import ScreenTargetingError


def invoke_uia_control(
    com_worker: Any,
    *,
    hwnd: int,
    automation_id: str = "",
    name: str = "",
    timeout_seconds: float = 5.0,
) -> dict[str, Any]:
    """Locate exact control in target HWND on MTA COM worker, refresh bounds, & Invoke()."""
    if com_worker is None:
        raise ScreenTargetingError("TARGET_UNSUPPORTED", "UIA COM worker is not available.")

    def _do_invoke(uia_client: Any) -> dict[str, Any]:
        import comtypes.client

        mod = comtypes.client.GetModule("UIAutomationCore.dll")
        root = uia_client.ElementFromHandle(int(hwnd))
        if root is None:
            raise ScreenTargetingError("TARGET_CHANGED", "Target window handle is no longer valid.")

        cond = None
        if automation_id:
            cond = uia_client.CreatePropertyCondition(mod.UIA_AutomationIdPropertyId, str(automation_id))
        elif name:
            cond = uia_client.CreatePropertyCondition(mod.UIA_NamePropertyId, str(name))
        if cond is None:
            raise ScreenTargetingError("TARGET_UNSUPPORTED", "No UIA identity property available for invocation.")

        el = root.FindFirst(mod.TreeScope_Descendants, cond)
        if el is None:
            raise ScreenTargetingError("TARGET_CHANGED", "Target UIA control could not be re-located.")
        if not bool(el.CurrentIsEnabled):
            raise ScreenTargetingError("TARGET_DISABLED", "Target UIA control is currently disabled.")
        if bool(el.CurrentIsOffscreen):
            raise ScreenTargetingError("TARGET_OFFSCREEN", "Target UIA control is currently offscreen.")

        rect = el.CurrentBoundingRectangle
        fresh_bounds = PhysicalBounds(
            left=int(rect.left),
            top=int(rect.top),
            right=int(rect.right),
            bottom=int(rect.bottom),
        )
        if not fresh_bounds.is_valid():
            raise ScreenTargetingError("GEOMETRY_INVALID", "Refreshed UIA bounding rectangle is invalid.")

        try:
            pattern_obj = el.GetCurrentPattern(mod.UIA_InvokePatternId)
            invoke_pat = pattern_obj.QueryInterface(mod.IUIAutomationInvokePattern)
        except Exception as exc:
            raise ScreenTargetingError("TARGET_UNSUPPORTED", f"Control does not support InvokePattern: {exc}") from exc

        invoke_pat.Invoke()
        return {
            "mechanism": "uia_invoke",
            "fresh_bounds": fresh_bounds,
            "submitted": True,
        }

    return com_worker.submit(_do_invoke, timeout_seconds=timeout_seconds)


def click_browser_element_live(
    browser_service: Any,
    *,
    descriptor: Any,
    expected_weakmap_token: str,
    page_id: str = "",
    timeout_seconds: float = 5.0,
) -> dict[str, Any]:
    """Revalidate WeakMap token & locator uniqueness on Playwright worker, then click(force=False)."""
    if browser_service is None:
        raise ScreenTargetingError("TARGET_UNSUPPORTED", "Managed browser service is not attached.")
    sm = (
        getattr(browser_service, "session_manager", None)
        or getattr(browser_service, "_sessions", None)
        or getattr(browser_service, "_session", None)
    )
    backend = getattr(sm, "_backend", None) if sm is not None else None
    if backend is None or not hasattr(backend, "_run_on_worker"):
        raise ScreenTargetingError("TARGET_UNSUPPORTED", "Playwright browser backend is not running.")

    from jarvis_lite.vision.browser.semantic_locator import (
        build_playwright_locator,
        check_locator_match_and_token,
    )

    def _do_click() -> dict[str, Any]:
        pid, page = backend._require_active_page_worker(page_id or None)
        count, live_token = check_locator_match_and_token(page, descriptor)
        if count == 0:
            raise ScreenTargetingError("TARGET_CHANGED", "Browser element is no longer present in DOM.")
        if count > 1:
            raise ScreenTargetingError("TARGET_AMBIGUOUS", f"Browser locator matched {count} elements.")
        if expected_weakmap_token and live_token != expected_weakmap_token:
            raise ScreenTargetingError(
                "TARGET_CHANGED",
                "DOM element was replaced since observation (WeakMap token mismatch).",
            )
        locator = build_playwright_locator(page, descriptor)
        if not locator.is_visible():
            raise ScreenTargetingError("TARGET_NOT_VISIBLE", "Browser target is not visible.")
        if not locator.is_enabled():
            raise ScreenTargetingError("TARGET_DISABLED", "Browser target is disabled.")
        box = locator.bounding_box()
        if not box or box.get("width", 0) <= 0 or box.get("height", 0) <= 0:
            raise ScreenTargetingError("GEOMETRY_INVALID", "Browser element bounding box is invalid.")

        # Normal Playwright click with actionability checks enabled (force=False always)
        locator.click(force=False, timeout=int(max(1.0, timeout_seconds) * 1000))
        return {
            "mechanism": "browser_click",
            "page_id": pid,
            "fresh_bounds": box,
            "submitted": True,
        }

    return backend._run_on_worker(_do_click, timeout_seconds=max(2.0, timeout_seconds + 1.0))


def verify_point_belongs_to_hwnd(x: int, y: int, expected_hwnd: int) -> bool:
    """Check Win32 WindowFromPoint / GetAncestor root owner matches expected_hwnd."""
    try:
        user32 = ctypes.windll.user32
        pt = ctypes.wintypes.POINT(int(x), int(y))
        hit_hwnd = user32.WindowFromPoint(pt)
        if not hit_hwnd:
            return False
        GA_ROOT = 2
        root_hwnd = user32.GetAncestor(hit_hwnd, GA_ROOT) or hit_hwnd
        return int(root_hwnd) == int(expected_hwnd) or int(hit_hwnd) == int(expected_hwnd)
    except Exception:
        return False
