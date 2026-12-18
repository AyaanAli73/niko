"""Smoke test for Part 8.1 UIA observation (synthetic & controlled Tkinter fixture)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.vision import ObservationStatus, ScreenObserverService
from jarvis_lite.vision.windows.tree_walker import (
    TraversalBudgets,
    UIAElementAdapter,
    traverse_uia_tree,
)


class _FakeElement(UIAElementAdapter):
    def __init__(self, rid, ct, name, *, pwd=False, aid="", bounds=(10, 10, 110, 40), children=()):
        self._rid = rid
        self._ct = ct
        self._name = name
        self._pwd = pwd
        self._aid = aid
        self._bounds = bounds
        self._children = list(children)
        self._next = None
        for idx in range(len(self._children) - 1):
            self._children[idx]._next = self._children[idx + 1]

    def get_runtime_id(self): return self._rid
    def get_control_type_id(self): return self._ct
    def get_is_password(self): return self._pwd
    def get_automation_id(self): return self._aid
    def get_class_name(self): return "FakeClass"
    def get_framework_id(self): return "FakeFW"
    def get_process_id(self): return 1234
    def get_name(self): return self._name
    def get_bounding_rectangle(self): return self._bounds
    def get_is_enabled(self): return True
    def get_is_offscreen(self): return False
    def get_is_keyboard_focusable(self): return True
    def get_has_keyboard_focus(self): return False
    def get_first_child(self): return self._children[0] if self._children else None
    def get_next_sibling(self): return self._next


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke test Part 8.1 UIA observation.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--fixture-window", action="store_true")
    parser.add_argument("--real-windows", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not (args.synthetic or args.fixture_window or args.real_windows):
        args.synthetic = True

    root = resolve_project_root()
    results: dict[str, Any] = {}

    if args.synthetic:
        tree = _FakeElement(
            (1,), 50032, "Sample Window",
            children=[
                _FakeElement((2,), 50000, "Save Draft", aid="btn_save"),
                _FakeElement((3,), 50004, "SYNTHETIC_CANARY", pwd=True, aid="txt_pwd"),
            ],
        )
        res = traverse_uia_tree(
            tree,
            budgets=TraversalBudgets(),
            session_id="smoke",
            observation_id="obs_smoke",
            target_hwnd=100,
            target_pid=1234,
            target_ctime="now",
            expires_at="2099-01-01T00:00:00+00:00",
        )
        serialized = json.dumps([e.to_safe_dict() for e in res.elements])
        results["synthetic"] = {
            "retained": res.retained_count,
            "redacted": res.redacted_count,
            "canary_leaked": "SYNTHETIC_CANARY" in serialized,
        }

    if args.fixture_window or args.real_windows:
        cfg = ConfigurationManager(project_root=root).load(
            runtime_overrides={"screen": {"enabled": True}}
        ).config
        svc = ScreenObserverService(config=cfg)
        proc = subprocess.Popen(
            [sys.executable, str(root / "tests" / "fixtures" / "uia" / "test_window.py")],
            cwd=str(root),
        )
        try:
            obs = None
            for _ in range(15):
                time.sleep(0.2)
                cand = svc.inspect_active_window(session_id="fixture_smoke")
                if cand.status in {ObservationStatus.OBSERVED, ObservationStatus.PARTIALLY_OBSERVED} and "JARVIS UIA Test Fixture" in cand.safe_window_title:
                    obs = cand
                    break
            if obs is None:
                results["fixture_window"] = {
                    "status": "PENDING_FOREGROUND",
                    "note": "Fixture launched, but host did not place it in foreground automatically.",
                }
            else:
                safe_json = json.dumps(obs.to_safe_dict())
                results["fixture_window"] = {
                    "status": obs.status.value,
                    "title": obs.safe_window_title,
                    "retained_elements": obs.retained_element_count,
                    "redacted_elements": obs.redacted_element_count,
                    "property_calls": obs.property_call_count,
                    "canary_leaked": "SYNTHETIC_CANARY_DO_NOT_READ_991" in safe_json,
                    "control_types": sorted({e.control_type.value for e in obs.elements}),
                }
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
            svc.shutdown()

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print("JARVIS Lite — UIA Smoke Test (Part 8.1)")
        for k, v in results.items():
            print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
