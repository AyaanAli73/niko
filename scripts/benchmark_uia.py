"""Benchmark Part 8.1 UIA traversal latency, property calls, snapshot size, and RSS."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from typing import Any

import psutil

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.vision import ObservationStatus, ScreenObserverService
from jarvis_lite.vision.windows.tree_walker import (
    TraversalBudgets,
    UIAElementAdapter,
    traverse_uia_tree,
)


class _BenchNode(UIAElementAdapter):
    def __init__(self, idx: int, children: list["_BenchNode"] | None = None) -> None:
        self._idx = idx
        self._children = children or []
        self._next = None
        for i in range(len(self._children) - 1):
            self._children[i]._next = self._children[i + 1]

    def get_runtime_id(self): return (self._idx,)
    def get_control_type_id(self): return 50000 if self._children == [] else 50033
    def get_is_password(self): return False
    def get_automation_id(self): return f"id_{self._idx}"
    def get_class_name(self): return "Button"
    def get_framework_id(self): return "Bench"
    def get_process_id(self): return 999
    def get_name(self): return f"Control {self._idx}"
    def get_bounding_rectangle(self): return (10, 10, 100, 40)
    def get_is_enabled(self): return True
    def get_is_offscreen(self): return False
    def get_is_keyboard_focusable(self): return True
    def get_has_keyboard_focus(self): return False
    def get_first_child(self): return self._children[0] if self._children else None
    def get_next_sibling(self): return self._next


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Part 8.1 UIA screen observation.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--fixture-window", action="store_true")
    parser.add_argument("--real-windows", action="store_true")
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not (args.synthetic or args.fixture_window or args.real_windows):
        args.synthetic = True

    root = resolve_project_root()
    proc = psutil.Process(os.getpid())
    baseline_rss_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    report: dict[str, Any] = {"benchmark": "part_8_1_uia", "baseline_rss_mb": baseline_rss_mb}

    if args.synthetic:
        tree = _BenchNode(0, [_BenchNode(i) for i in range(1, 51)])
        latencies: list[float] = []
        last_bytes = 0
        for _ in range(max(3, int(args.iterations))):
            t0 = time.perf_counter()
            res = traverse_uia_tree(
                tree,
                budgets=TraversalBudgets(),
                session_id="bench",
                observation_id="obs_bench",
                target_hwnd=1,
                target_pid=999,
                target_ctime="now",
                expires_at="2099-01-01T00:00:00+00:00",
            )
            latencies.append((time.perf_counter() - t0) * 1000.0)
            last_bytes = len(json.dumps([e.to_safe_dict() for e in res.elements]).encode("utf-8"))
        report["synthetic_51_nodes"] = {
            "median_ms": round(statistics.median(latencies), 3),
            "p95_ms": round(max(latencies), 3),
            "serialized_bytes": last_bytes,
        }

    if args.fixture_window or args.real_windows:
        cfg = ConfigurationManager(project_root=root).load(
            runtime_overrides={"screen": {"enabled": True}}
        ).config
        svc = ScreenObserverService(config=cfg)
        child = subprocess.Popen(
            [sys.executable, str(root / "tests" / "fixtures" / "uia" / "test_window.py")],
            cwd=str(root),
        )
        try:
            latencies_real: list[float] = []
            last_obs = None
            for _ in range(12):
                time.sleep(0.2)
                t0 = time.perf_counter()
                cand = svc.inspect_active_window(session_id="bench_real")
                dt = (time.perf_counter() - t0) * 1000.0
                if cand.status in {ObservationStatus.OBSERVED, ObservationStatus.PARTIALLY_OBSERVED} and "JARVIS UIA Test Fixture" in cand.safe_window_title:
                    latencies_real.append(dt)
                    last_obs = cand
                    if len(latencies_real) >= max(3, int(args.iterations)):
                        break
            if latencies_real and last_obs is not None:
                snap_bytes = len(json.dumps(last_obs.to_safe_dict()).encode("utf-8"))
                report["fixture_window"] = {
                    "samples": len(latencies_real),
                    "cold_ms": round(latencies_real[0], 2),
                    "warm_median_ms": round(statistics.median(latencies_real[1:] or latencies_real), 2),
                    "p95_ms": round(max(latencies_real), 2),
                    "retained_elements": last_obs.retained_element_count,
                    "property_calls": last_obs.property_call_count,
                    "serialized_bytes": snap_bytes,
                }
            else:
                report["fixture_window"] = {"status": "PENDING_FOREGROUND"}
        finally:
            child.terminate()
            try:
                child.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                child.kill()
            svc.shutdown()

    report["after_rss_mb"] = round(proc.memory_info().rss / (1024 * 1024), 2)
    if args.save_report:
        out = root / "data" / "benchmarks" / "uia_benchmark_latest.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report, indent=2) if args.json else f"UIA Benchmark: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
