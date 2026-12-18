"""Benchmark Part 8.2 browser DOM observation latency, snapshot size, and memory."""

from __future__ import annotations

import argparse
import http.server
import json
import os
import socketserver
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import Any

import psutil

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.vision import BrowserObservationService
from jarvis_lite.vision.browser import build_elements_from_raw, compute_document_identity


def _start_fixture_server(directory: Path):
    class _QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(directory), **kwargs)

        def log_message(self, format, *args):
            pass

    srv = socketserver.TCPServer(("127.0.0.1", 0), _QuietHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, port


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Part 8.2 browser DOM observation.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--local-fixture", action="store_true")
    parser.add_argument("--real-browser", action="store_true")
    parser.add_argument("--iterations", type=int, default=5)
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not (args.synthetic or args.local_fixture or args.real_browser):
        args.synthetic = True

    root = resolve_project_root()
    proc = psutil.Process(os.getpid())
    baseline_rss_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    report: dict[str, Any] = {"benchmark": "part_8_2_browser_observation", "baseline_rss_mb": baseline_rss_mb}

    if args.synthetic:
        cfg = ConfigurationManager(project_root=root).load().config
        raw = {
            "title": "Bench Page",
            "url": "http://127.0.0.1:8000/index.html",
            "time_origin": "1",
            "viewport_width": 1280,
            "viewport_height": 720,
            "elements": [
                {"token": f"t{i}", "tag": "button", "role": "button", "raw_name": f"Btn {i}", "rect": {"x": 10, "y": 10, "width": 80, "height": 30}}
                for i in range(40)
            ],
        }
        lats: list[float] = []
        last_bytes = 0
        for _ in range(max(3, int(args.iterations))):
            t0 = time.perf_counter()
            els, _, _ = build_elements_from_raw(
                raw,
                cfg=cfg.screen.browser,
                trusted_session_id="b",
                browser_session_id="bs",
                page_id="p",
                nav_generation=1,
                document_identity=compute_document_identity(raw),
                observation_id="o",
                expires_at="2099-01-01T00:00:00+00:00",
            )
            lats.append((time.perf_counter() - t0) * 1000.0)
            last_bytes = len(json.dumps([e.to_safe_dict() for e in els]).encode("utf-8"))
        report["synthetic_40_nodes"] = {
            "median_ms": round(statistics.median(lats), 3),
            "p95_ms": round(max(lats), 3),
            "serialized_bytes": last_bytes,
        }

    if args.local_fixture or args.real_browser:
        fixture_dir = root / "tests" / "fixtures" / "browser_observation"
        srv, port = _start_fixture_server(fixture_dir)
        cfg_mgr = ConfigurationManager(project_root=root)
        cfg_mgr.load(
            runtime_overrides={
                "browser": {"enabled": True},
                "screen": {"enabled": True, "browser": {"enabled": True}},
            }
        )
        b_svc = BrowserToolService(config_manager=cfg_mgr, allow_test_fixture_loopback=True)
        obs_svc = BrowserObservationService(config=cfg_mgr.get_config(), browser_service=b_svc)
        try:
            b_svc.launch(headless=True)
            b_svc.navigate(f"http://127.0.0.1:{port}/index.html")
            lats_real: list[float] = []
            last_obs = None
            for _ in range(max(3, int(args.iterations))):
                t0 = time.perf_counter()
                last_obs = obs_svc.observe_current_page(session_id="bench_real")
                lats_real.append((time.perf_counter() - t0) * 1000.0)
            snap_bytes = len(json.dumps(last_obs.to_safe_dict()).encode("utf-8")) if last_obs else 0
            report["local_fixture"] = {
                "samples": len(lats_real),
                "cold_ms": round(lats_real[0], 2),
                "warm_median_ms": round(statistics.median(lats_real[1:] or lats_real), 2),
                "p95_ms": round(max(lats_real), 2),
                "retained_elements": last_obs.retained_element_count if last_obs else 0,
                "visited_nodes": last_obs.visited_node_count if last_obs else 0,
                "serialized_bytes": snap_bytes,
            }
        finally:
            obs_svc.shutdown()
            b_svc.close_owned_resources()
            srv.shutdown()
            srv.server_close()

    report["after_rss_mb"] = round(proc.memory_info().rss / (1024 * 1024), 2)
    if args.save_report:
        out = root / "data" / "benchmarks" / "browser_observation_benchmark_latest.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report, indent=2) if args.json else f"Browser Observation Benchmark: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
