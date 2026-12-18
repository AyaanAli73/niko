"""Foundation performance & storage benchmark utility (Phase 01, Part 1.5)."""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.logging_setup import LOGGER_NAMESPACE

MIB = 1024 * 1024

PROVISIONAL_TARGETS = {
    "interactive_startup_ms": 2000.0,
    "idle_memory_mib": 150.0,
    "basic_command_ms": 250.0,
    "lightweight_p95_ms": 500.0,
}


def compute_latency_stats(samples_ms: list[float]) -> dict[str, Any]:
    """Compute min, mean, max, and p95 (only when >= 5 samples) from timing samples."""
    if not samples_ms:
        return {"count": 0, "min_ms": None, "mean_ms": None, "max_ms": None, "p95_ms": None}
    ordered = sorted(samples_ms)
    n = len(ordered)
    p95 = None
    if n >= 5:
        idx = min(n - 1, int(round(0.95 * (n - 1))))
        p95 = round(ordered[idx], 2)
    return {
        "count": n,
        "min_ms": round(ordered[0], 2),
        "mean_ms": round(sum(ordered) / n, 2),
        "max_ms": round(ordered[-1], 2),
        "p95_ms": p95,
    }


def measure_directory_bytes(path: Path) -> int | None:
    """Measure apparent file bytes inside path without following external symlinks."""
    if not path.exists():
        return None
    total = 0
    try:
        for root, dirs, files in os.walk(path, followlinks=False):
            # Prune symlinked directories
            dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
            for fname in files:
                fpath = Path(root) / fname
                try:
                    if not fpath.is_symlink():
                        total += fpath.stat().st_size
                except OSError:
                    continue
    except OSError:
        return None
    return total


def collect_storage_audit(project_root: Path) -> dict[str, Any]:
    """Measure bounded storage sizes across project directories in MiB."""
    targets = {
        "jarvis_lite_mib": project_root / "jarvis_lite",
        "diagnostics_code_mib": project_root / "diagnostics",
        "tests_mib": project_root / "tests",
        "docs_mib": project_root / "docs",
        "venv_mib": project_root / ".venv",
        "data_diagnostics_mib": project_root / "data" / "diagnostics",
        "logs_mib": project_root / "logs",
        "models_mib": project_root / "models",
    }
    sizes: dict[str, float | None] = {}
    for key, path in targets.items():
        b = measure_directory_bytes(path)
        sizes[key] = round(b / MIB, 2) if b is not None else None
    return sizes


def run_benchmark(
    *,
    mode: str = "quick",
    iterations: int = 5,
    scenario: str = "idle-desktop",
    project_root: Path | None = None,
) -> dict[str, Any]:
    """Run lightweight foundation benchmarks without loading AI models."""
    root = (project_root or resolve_project_root()).resolve()
    proc = psutil.Process(os.getpid())
    warnings: list[str] = []

    # 1. Startup & shutdown timing
    t0 = time.perf_counter()
    app = JarvisApplication(project_root=root)
    snapshot = app.initialize()
    startup_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    idle_rss_mib = round(proc.memory_info().rss / MIB, 2)
    proc.cpu_percent(interval=None)
    time.sleep(0.2)
    idle_cpu_pct = round(float(proc.cpu_percent(interval=None)), 2)

    # 2. Repeated lightweight command sequence
    lightweight_cmds = ["help", "version", "ram", "profile"]
    mem_before = round(proc.memory_info().rss / MIB, 2)
    peak_mem = mem_before
    cmd_timings: dict[str, list[float]] = {c: [] for c in lightweight_cmds}
    all_light_ms: list[float] = []

    for _ in range(iterations):
        for cmd in lightweight_cmds:
            c0 = time.perf_counter()
            app.command_service.process_text(cmd)
            dt_ms = (time.perf_counter() - c0) * 1000.0
            cmd_timings[cmd].append(dt_ms)
            all_light_ms.append(dt_ms)
            rss_now = round(proc.memory_info().rss / MIB, 2)
            if rss_now > peak_mem:
                peak_mem = rss_now

    mem_after = round(proc.memory_info().rss / MIB, 2)

    # 3. Diagnostic command timing
    diag_timings: dict[str, dict[str, Any]] = {}
    for dcmd in ("status", "resources", "doctor"):
        d0 = time.perf_counter()
        app.command_service.process_text(dcmd)
        diag_timings[dcmd] = {"duration_ms": round((time.perf_counter() - d0) * 1000.0, 2)}

    handler_count = len(logging.getLogger(LOGGER_NAMESPACE).handlers)
    thread_count = threading.active_count()

    s0 = time.perf_counter()
    app.shutdown()
    shutdown_ms = round((time.perf_counter() - s0) * 1000.0, 2)

    # 4. One-shot subprocess latency (standard mode)
    oneshot_ms: float | None = None
    if mode == "standard":
        sub0 = time.perf_counter()
        sub = subprocess.run(
            [sys.executable, "-m", "jarvis_lite", "--command", "version", "--json"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if sub.returncode == 0:
            oneshot_ms = round((time.perf_counter() - sub0) * 1000.0, 2)

    light_stats = compute_latency_stats(all_light_ms)
    storage = collect_storage_audit(root)

    if startup_ms > PROVISIONAL_TARGETS["interactive_startup_ms"]:
        warnings.append(
            f"Startup latency ({startup_ms} ms) exceeded provisional target "
            f"({PROVISIONAL_TARGETS['interactive_startup_ms']} ms) due to live PowerShell hardware queries."
        )

    return {
        "schema_version": 1,
        "project": "JARVIS Lite",
        "phase": "01",
        "part": "1.5",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scenario": scenario,
        "python": {"version": platform.python_version(), "executable": sys.executable},
        "platform": {"system": platform.system(), "release": platform.release(), "machine": platform.machine()},
        "hardware_profile": snapshot.effective_profile,
        "benchmark_settings": {"mode": mode, "iterations": iterations},
        "startup": {"in_process_init_ms": startup_ms, "oneshot_subprocess_ms": oneshot_ms},
        "memory": {
            "idle_rss_mib": idle_rss_mib,
            "before_sequence_mib": mem_before,
            "peak_rss_mib": peak_mem,
            "after_sequence_mib": mem_after,
            "system_available_mib": round(psutil.virtual_memory().available / MIB, 1),
        },
        "cpu": {"idle_process_cpu_percent": idle_cpu_pct, "active_threads": thread_count, "log_handlers": handler_count},
        "command_latency": {
            "lightweight_aggregate": light_stats,
            "per_command_mean_ms": {k: round(sum(v) / len(v), 2) for k, v in cmd_timings.items()},
            "diagnostic_commands": diag_timings,
        },
        "shutdown": {"cleanup_ms": shutdown_ms},
        "storage": storage,
        "targets": PROVISIONAL_TARGETS,
        "warnings": warnings,
        "limitations": [
            "psutil process cpu_percent is unnormalized across logical cores.",
            "Startup timing includes live PowerShell CIM queries when profile is 'auto'.",
        ],
    }


def save_benchmark_report(report: dict[str, Any], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = output_dir / f"foundation_benchmark_{ts}.json"
    counter = 1
    while out.exists():
        out = output_dir / f"foundation_benchmark_{ts}_{counter}.json"
        counter += 1
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.benchmark_foundation",
        description="JARVIS Lite Phase 01 foundation benchmark utility.",
    )
    parser.add_argument("--quick", action="store_true", help="Run quick benchmark (default).")
    parser.add_argument("--standard", action="store_true", help="Run standard benchmark + subprocess timing.")
    parser.add_argument("--iterations", type=int, default=5, help="Command loop iterations (1-50).")
    parser.add_argument("--scenario", type=str, default="idle-desktop", help="User-labeled scenario.")
    parser.add_argument("--json", action="store_true", help="Output JSON only.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON report to data/benchmarks/.")
    args = parser.parse_args(argv)

    if not (1 <= args.iterations <= 50):
        print("Error: --iterations must be between 1 and 50.", file=sys.stderr)
        return 2

    mode = "standard" if args.standard else "quick"
    try:
        report = run_benchmark(mode=mode, iterations=args.iterations, scenario=args.scenario)
        saved_path: Path | None = None
        if args.save_report:
            saved_path = save_benchmark_report(report, resolve_project_root() / "data" / "benchmarks")

        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print("==============================================")
            print("    JARVIS LITE - FOUNDATION BENCHMARK")
            print("==============================================")
            print(f"Mode / Scenario : {mode} / {report['scenario']}")
            print(f"Profile         : {report['hardware_profile']}")
            print(f"Init Startup    : {report['startup']['in_process_init_ms']} ms")
            print(f"One-Shot Subproc: {report['startup']['oneshot_subprocess_ms']} ms")
            print(f"Idle / Peak RSS : {report['memory']['idle_rss_mib']} / {report['memory']['peak_rss_mib']} MiB")
            print(f"Lightweight Mean: {report['command_latency']['lightweight_aggregate']['mean_ms']} ms")
            print(f"Lightweight p95 : {report['command_latency']['lightweight_aggregate']['p95_ms']} ms")
            if saved_path:
                print(f"Saved Report    : {saved_path}")
            print("==============================================")
        return 0
    except KeyboardInterrupt:
        print("\nBenchmark interrupted.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"Benchmark error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
