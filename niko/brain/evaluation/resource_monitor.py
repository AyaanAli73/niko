"""PSUtil CPU and sampled working-set memory monitoring for Phase 05 evaluation."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

import psutil


def _safe_rss_mb(pid: int | None) -> float | None:
    if pid is None:
        return None
    try:
        proc = psutil.Process(pid)
        return round(proc.memory_info().rss / (1024 * 1024), 2)
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        return None


def _safe_cpu_pct(proc: psutil.Process) -> float:
    try:
        return round(proc.cpu_percent(interval=None), 2)
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        return 0.0


class ResourceSampler:
    """Bounded interval sampler for assistant & llama-server RSS/CPU during evaluation."""

    def __init__(self, *, sample_interval_sec: float = 0.25, child_pid_getter: Any = None) -> None:
        self._interval = max(0.05, float(sample_interval_sec))
        self._child_pid_getter = child_pid_getter
        self._main_proc = psutil.Process(os.getpid())
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.main_rss_samples_mb: list[float] = []
        self.child_rss_samples_mb: list[float] = []
        self.cpu_samples_pct: list[float] = []
        self.idle_main_rss_mb: float | None = None
        self.system_available_ram_start_mb: float | None = None
        self.system_available_ram_end_mb: float | None = None

    def start(self) -> None:
        vm = psutil.virtual_memory()
        self.system_available_ram_start_mb = round(vm.available / (1024 * 1024), 2)
        self.idle_main_rss_mb = _safe_rss_mb(self._main_proc.pid)
        _ = _safe_cpu_pct(self._main_proc)
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="eval-resource-sampler", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            m_rss = _safe_rss_mb(self._main_proc.pid)
            if m_rss is not None:
                self.main_rss_samples_mb.append(m_rss)
            self.cpu_samples_pct.append(_safe_cpu_pct(self._main_proc))
            if callable(self._child_pid_getter):
                cpid = self._child_pid_getter()
                c_rss = _safe_rss_mb(cpid)
                if c_rss is not None:
                    self.child_rss_samples_mb.append(c_rss)

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        vm = psutil.virtual_memory()
        self.system_available_ram_end_mb = round(vm.available / (1024 * 1024), 2)
        end_main = _safe_rss_mb(self._main_proc.pid)
        return {
            "measurement_method": "psutil_periodic_sampling",
            "sampling_interval_seconds": self._interval,
            "note": "Sampled peak RSS reflects periodic polling intervals, not instantaneous peak.",
            "main_idle_rss_mb": self.idle_main_rss_mb,
            "main_active_rss_mb": end_main,
            "main_peak_sampled_rss_mb": max(self.main_rss_samples_mb) if self.main_rss_samples_mb else end_main,
            "runtime_peak_sampled_rss_mb": max(self.child_rss_samples_mb) if self.child_rss_samples_mb else None,
            "system_available_ram_start_mb": self.system_available_ram_start_mb,
            "system_available_ram_end_mb": self.system_available_ram_end_mb,
            "main_avg_cpu_percent": round(sum(self.cpu_samples_pct) / len(self.cpu_samples_pct), 2)
            if self.cpu_samples_pct
            else 0.0,
            "sample_count": len(self.main_rss_samples_mb),
        }


def collect_host_resource_snapshot(project_root: Path) -> dict[str, Any]:
    """Non-intrusive host RAM, CPU, and disk reserve snapshot."""
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(project_root))
    return {
        "system_total_ram_mb": round(vm.total / (1024 * 1024), 2),
        "system_available_ram_mb": round(vm.available / (1024 * 1024), 2),
        "disk_free_gb": round(disk.free / (1024 * 1024 * 1024), 2),
        "logical_cpus": psutil.cpu_count(logical=True),
        "physical_cpus": psutil.cpu_count(logical=False),
        "process_rss_mb": _safe_rss_mb(os.getpid()),
        "sampled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
