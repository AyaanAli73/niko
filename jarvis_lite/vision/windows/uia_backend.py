"""Native Windows UI Automation backend wrapping ElementFromHandle & ControlViewWalker."""

from __future__ import annotations

import threading
import time
from typing import Any

from jarvis_lite.vision.errors import VisionObservationError
from jarvis_lite.vision.windows.com_worker import UiaComWorker
from jarvis_lite.vision.windows.tree_walker import (
    TraversalBudgets,
    TraversalResult,
    UIAElementAdapter,
    traverse_uia_tree,
)


def probe_uia_availability() -> tuple[bool, str]:
    """Check whether comtypes and UIAutomationCore.dll are importable without running COM."""
    try:
        import importlib.util

        if importlib.util.find_spec("comtypes") is None:
            return False, "comtypes dependency missing."
        import comtypes.client

        mod = comtypes.client.GetModule("UIAutomationCore.dll")
        if not hasattr(mod, "IUIAutomation"):
            return False, "IUIAutomation interface unavailable in UIAutomationCore.dll."
        return True, f"comtypes {getattr(__import__('comtypes'), '__version__', '')} + UIAutomationCore.dll ready."
    except Exception as exc:  # noqa: BLE001
        return False, f"UIA probe failed: {exc}"


class ComtypesElementAdapter(UIAElementAdapter):
    """Strictly read-only adapter over IUIAutomationElement + IUIAutomationTreeWalker."""

    def __init__(self, element: Any, walker: Any) -> None:
        self._el = element
        self._walker = walker

    def get_runtime_id(self) -> tuple[int, ...]:
        try:
            rid = self._el.GetRuntimeId()
            return tuple(int(x) for x in rid) if rid else ()
        except Exception:  # noqa: BLE001
            return ()

    def get_control_type_id(self) -> int | None:
        try:
            return int(self._el.CurrentControlType)
        except Exception:  # noqa: BLE001
            return None

    def get_is_password(self) -> bool | None:
        try:
            return bool(self._el.CurrentIsPassword)
        except Exception:  # noqa: BLE001
            return None

    def get_automation_id(self) -> str:
        try:
            return str(self._el.CurrentAutomationId or "")
        except Exception:  # noqa: BLE001
            return ""

    def get_class_name(self) -> str:
        try:
            return str(self._el.CurrentClassName or "")
        except Exception:  # noqa: BLE001
            return ""

    def get_framework_id(self) -> str:
        try:
            return str(self._el.CurrentFrameworkId or "")
        except Exception:  # noqa: BLE001
            return ""

    def get_process_id(self) -> int | None:
        try:
            return int(self._el.CurrentProcessId)
        except Exception:  # noqa: BLE001
            return None

    def get_name(self) -> str:
        try:
            return str(self._el.CurrentName or "")
        except Exception:  # noqa: BLE001
            return ""

    def get_bounding_rectangle(self) -> Any:
        try:
            return self._el.CurrentBoundingRectangle
        except Exception:  # noqa: BLE001
            return None

    def get_is_enabled(self) -> bool | None:
        try:
            return bool(self._el.CurrentIsEnabled)
        except Exception:  # noqa: BLE001
            return None

    def get_is_offscreen(self) -> bool | None:
        try:
            return bool(self._el.CurrentIsOffscreen)
        except Exception:  # noqa: BLE001
            return None

    def get_is_keyboard_focusable(self) -> bool | None:
        try:
            return bool(self._el.CurrentIsKeyboardFocusable)
        except Exception:  # noqa: BLE001
            return None

    def get_has_keyboard_focus(self) -> bool | None:
        try:
            return bool(self._el.CurrentHasKeyboardFocus)
        except Exception:  # noqa: BLE001
            return None

    def get_first_child(self) -> ComtypesElementAdapter | None:
        try:
            ch = self._walker.GetFirstChildElement(self._el)
            return ComtypesElementAdapter(ch, self._walker) if ch else None
        except Exception:  # noqa: BLE001
            return None

    def get_next_sibling(self) -> ComtypesElementAdapter | None:
        try:
            sib = self._walker.GetNextSiblingElement(self._el)
            return ComtypesElementAdapter(sib, self._walker) if sib else None
        except Exception:  # noqa: BLE001
            return None


class WindowsUiaBackend:
    """Executes read-only ElementFromHandle traversal inside the dedicated COM MTA worker."""

    def __init__(self, worker: UiaComWorker | None = None) -> None:
        self._worker = worker or UiaComWorker()

    def observe_hwnd(
        self,
        *,
        hwnd: int,
        tree_view: str,
        budgets: TraversalBudgets,
        session_id: str,
        observation_id: str,
        target_pid: int,
        target_ctime: str,
        expires_at: str,
        cancel_event: threading.Event | None = None,
    ) -> TraversalResult:
        if hwnd <= 0:
            raise VisionObservationError("TARGET_UNAVAILABLE", "Invalid foreground HWND.")
        deadline = time.monotonic() + float(budgets.timeout_seconds)

        def _work(uia_client: Any) -> TraversalResult:
            root_el = uia_client.ElementFromHandle(int(hwnd))
            if not root_el:
                raise VisionObservationError("TARGET_UNAVAILABLE", "UIA ElementFromHandle returned null.")
            walker = uia_client.ContentViewWalker if tree_view == "content" else uia_client.ControlViewWalker
            adapter = ComtypesElementAdapter(root_el, walker)
            return traverse_uia_tree(
                adapter,
                budgets=budgets,
                session_id=session_id,
                observation_id=observation_id,
                target_hwnd=hwnd,
                target_pid=target_pid,
                target_ctime=target_ctime,
                expires_at=expires_at,
                cancel_event=cancel_event,
                deadline_monotonic=deadline,
            )

        try:
            return self._worker.submit(_work, timeout_seconds=budgets.timeout_seconds)
        except VisionObservationError:
            raise
        except TimeoutError as exc:
            raise VisionObservationError("TIMEOUT", f"UIA worker timed out: {exc}") from exc
        except Exception as exc:  # noqa: BLE001
            raise VisionObservationError("PROVIDER_UNRESPONSIVE", f"UIA observation failed: {exc}") from exc

    def shutdown(self) -> None:
        self._worker.shutdown()
