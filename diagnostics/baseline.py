"""Lightweight, low-impact system performance baseline sampling."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any, Callable

from diagnostics.hardware import HIGH_MEMORY_PRESSURE_PERCENT, collect_memory_info

try:
    import psutil  # type: ignore[import-untyped]
except ImportError:
    psutil = None  # type: ignore[assignment]


@dataclass
class BaselineMetrics:
    """Aggregated CPU and memory metrics over a short sampling window."""

    scenario: str
    duration_seconds: float
    sample_count: int
    avg_cpu_percent: float | None
    peak_cpu_percent: float | None
    avg_available_ram_mib: float | None
    min_available_ram_mib: float | None
    memory_pressure: str  # "normal", "high", "unknown"

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


def _default_cpu_reader() -> float | None:
    if psutil is None:
        return None
    try:
        return float(psutil.cpu_percent(interval=None))
    except (OSError, RuntimeError):
        return None


def _default_mem_reader() -> tuple[float | None, float | None]:
    mem = collect_memory_info()
    return (mem.available_mib, mem.usage_percent)


def run_baseline_sampling(
    duration_seconds: float = 5.0,
    scenario: str = "idle",
    interval_seconds: float = 1.0,
    cpu_reader: Callable[[], float | None] | None = None,
    mem_reader: Callable[[], tuple[float | None, float | None]] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock_fn: Callable[[], float] = time.monotonic,
) -> BaselineMetrics:
    """Sample CPU utilization and available RAM over a short, low-impact window."""
    read_cpu = cpu_reader or _default_cpu_reader
    read_mem = mem_reader or _default_mem_reader

    # Prime psutil cpu_percent if using default reader
    if cpu_reader is None and psutil is not None:
        try:
            psutil.cpu_percent(interval=None)
        except (OSError, RuntimeError):
            pass

    start = clock_fn()
    cpu_samples: list[float] = []
    avail_ram_samples: list[float] = []
    usage_pct_samples: list[float] = []
    sample_count = 0

    target_samples = max(1, int(round(duration_seconds / max(interval_seconds, 0.1))))
    for i in range(target_samples):
        if i > 0:
            sleep_fn(interval_seconds)
        cpu_val = read_cpu()
        avail_mib, usage_pct = read_mem()
        if cpu_val is not None:
            cpu_samples.append(cpu_val)
        if avail_mib is not None:
            avail_ram_samples.append(avail_mib)
        if usage_pct is not None:
            usage_pct_samples.append(usage_pct)
        sample_count += 1

    elapsed = round(max(0.0, clock_fn() - start), 2)

    avg_cpu = round(sum(cpu_samples) / len(cpu_samples), 1) if cpu_samples else None
    peak_cpu = round(max(cpu_samples), 1) if cpu_samples else None
    avg_ram = (
        round(sum(avail_ram_samples) / len(avail_ram_samples), 1)
        if avail_ram_samples
        else None
    )
    min_ram = round(min(avail_ram_samples), 1) if avail_ram_samples else None

    if usage_pct_samples:
        max_usage = max(usage_pct_samples)
        pressure = "high" if max_usage >= HIGH_MEMORY_PRESSURE_PERCENT else "normal"
    else:
        pressure = "unknown"

    return BaselineMetrics(
        scenario=scenario,
        duration_seconds=elapsed if elapsed > 0 else round(duration_seconds, 2),
        sample_count=sample_count,
        avg_cpu_percent=avg_cpu,
        peak_cpu_percent=peak_cpu,
        avg_available_ram_mib=avg_ram,
        min_available_ram_mib=min_ram,
        memory_pressure=pressure,
    )
