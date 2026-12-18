"""Tests for Part 8.1 bounded UIA traversal limits, cycle rejection, and partial reporting."""

from __future__ import annotations

from jarvis_lite.vision.windows.tree_walker import (
    TraversalBudgets,
    UIAElementAdapter,
    traverse_uia_tree,
)


class _Node(UIAElementAdapter):
    def __init__(self, rid, name, ct=50033, children=()):
        self._rid = rid
        self._name = name
        self._ct = ct
        self._children = list(children)
        self._next = None
        for i in range(len(self._children) - 1):
            self._children[i]._next = self._children[i + 1]

    def get_runtime_id(self): return self._rid
    def get_control_type_id(self): return self._ct
    def get_is_password(self): return False
    def get_automation_id(self): return self._name
    def get_class_name(self): return "Node"
    def get_framework_id(self): return "Test"
    def get_process_id(self): return 100
    def get_name(self): return self._name
    def get_bounding_rectangle(self): return (0, 0, 100, 30)
    def get_is_enabled(self): return True
    def get_is_offscreen(self): return False
    def get_is_keyboard_focusable(self): return True
    def get_has_keyboard_focus(self): return False
    def get_first_child(self): return self._children[0] if self._children else None
    def get_next_sibling(self): return self._next


def test_depth_element_child_and_cycle_limits() -> None:
    deep = _Node((1,), "root", 50032, [
        _Node((2,), "d1", children=[
            _Node((3,), "d2", children=[
                _Node((4,), "d3", ct=50000),
            ]),
        ]),
    ])
    res_depth = traverse_uia_tree(
        deep,
        budgets=TraversalBudgets(max_depth=2, max_elements=50),
        session_id="s",
        observation_id="o",
        target_hwnd=1,
        target_pid=100,
        target_ctime="t",
        expires_at="2099-01-01T00:00:00+00:00",
    )
    assert res_depth.complete is False
    assert res_depth.max_observed_depth == 2
    assert any("depth" in r.lower() for r in res_depth.truncation_reasons)

    wide = _Node((10,), "root", 50032, [_Node((100 + i,), f"b{i}", 50000) for i in range(10)])
    res_wide = traverse_uia_tree(
        wide,
        budgets=TraversalBudgets(max_children_per_node=3, max_elements=5),
        session_id="s",
        observation_id="o",
        target_hwnd=1,
        target_pid=100,
        target_ctime="t",
        expires_at="2099-01-01T00:00:00+00:00",
    )
    assert res_wide.retained_count == 4  # root + 3 children
    assert res_wide.complete is False

    # Duplicate runtime ID cycle guard
    dup_child = _Node((1,), "dup_root", 50000)
    cyc = _Node((1,), "root", 50032, [dup_child])
    res_cyc = traverse_uia_tree(
        cyc,
        budgets=TraversalBudgets(),
        session_id="s",
        observation_id="o",
        target_hwnd=1,
        target_pid=100,
        target_ctime="t",
        expires_at="2099-01-01T00:00:00+00:00",
    )
    assert res_cyc.retained_count == 1
