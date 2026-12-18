"""Tests for Part 8.1 cancellation, timeout, and COM worker shutdown cleanup."""

from __future__ import annotations

import threading
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.models import ObservationStatus
from jarvis_lite.vision.uia import WindowsUiaService
from jarvis_lite.vision.windows.tree_walker import (
    TraversalBudgets,
    UIAElementAdapter,
    traverse_uia_tree,
)


class _LoopNode(UIAElementAdapter):
    def __init__(self, idx: int) -> None:
        self._idx = idx

    def get_runtime_id(self): return (self._idx,)
    def get_control_type_id(self): return 50000
    def get_is_password(self): return False
    def get_automation_id(self): return f"id_{self._idx}"
    def get_class_name(self): return "Btn"
    def get_framework_id(self): return "Test"
    def get_process_id(self): return 1
    def get_name(self): return f"B{self._idx}"
    def get_bounding_rectangle(self): return (0, 0, 50, 20)
    def get_is_enabled(self): return True
    def get_is_offscreen(self): return False
    def get_is_keyboard_focusable(self): return True
    def get_has_keyboard_focus(self): return False
    def get_first_child(self): return _LoopNode(self._idx + 1)
    def get_next_sibling(self): return None


def test_pre_cancelled_observation_and_traversal_cancellation() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"screen": {"enabled": True}}
    ).config
    svc = WindowsUiaService(config=cfg)
    tok = threading.Event()
    tok.set()
    res = svc.observe_active_window(session_id="c1", cancel_event=tok)
    assert res.status == ObservationStatus.CANCELLED
    svc.shutdown()
    live = [t.name for t in threading.enumerate() if t.is_alive()]
    assert "jarvis-uia-com-worker" not in live

    trav = traverse_uia_tree(
        _LoopNode(1),
        budgets=TraversalBudgets(max_depth=8, max_elements=200),
        session_id="c1",
        observation_id="o1",
        target_hwnd=1,
        target_pid=1,
        target_ctime="t",
        expires_at="2099-01-01T00:00:00+00:00",
        cancel_event=tok,
    )
    assert trav.cancelled is True
    assert trav.retained_count == 0
