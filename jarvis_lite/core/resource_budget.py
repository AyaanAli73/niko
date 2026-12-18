"""On-demand resource snapshot and admission budget evaluation."""

from __future__ import annotations

import os
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import PerformanceConfig

try:
    import psutil  # type: ignore[import-untyped]
except ImportError:
    psutil = None  # type: ignore[assignment]

MIB = 1024 * 1024
GIB = 1024 * 1024 * 1024

RECOGNIZED_OPERATIONS = frozenset(
    {
        "command_processing",
        "local_llm",
        "speech_recognition",
        "speech_synthesis",
        "ocr",
        "browser_automation",
    }
)


@dataclass(frozen=True)
class ResourceSnapshot:
    """Point-in-time CPU, RAM, process RSS, and disk snapshot."""

    system_total_ram_mb: float | None
    system_available_ram_mb: float | None
    process_rss_mb: float | None
    cpu_percent: float | None
    disk_free_gb: float | None
    logical_cpus: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AdmissionDecision:
    """Result of evaluating whether a future operation fits resource budgets."""

    decision: str  # ALLOWED, ALLOWED_WITH_WARNING, DEFERRED, REJECTED, UNKNOWN
    operation: str
    reasons: list[str] = field(default_factory=list)
    effective_cpu_threads: int = 1
    snapshot: ResourceSnapshot | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        return data


def take_resource_snapshot(target_dir: Path | None = None) -> ResourceSnapshot:
    """Collect an on-demand system and process resource snapshot."""
    logical = os.cpu_count() or 1
    total_mb: float | None = None
    avail_mb: float | None = None
    rss_mb: float | None = None
    cpu_pct: float | None = None
    disk_gb: float | None = None

    if psutil is not None:
        try:
            vm = psutil.virtual_memory()
            total_mb = round(vm.total / MIB, 1)
            avail_mb = round(vm.available / MIB, 1)
            cpu_pct = round(float(psutil.cpu_percent(interval=0.05)), 1)
            proc = psutil.Process(os.getpid())
            rss_mb = round(proc.memory_info().rss / MIB, 1)
        except (OSError, RuntimeError):
            pass

    try:
        usage = shutil.disk_usage(target_dir or Path.cwd())
        disk_gb = round(usage.free / GIB, 2)
    except OSError:
        disk_gb = None

    return ResourceSnapshot(
        system_total_ram_mb=total_mb,
        system_available_ram_mb=avail_mb,
        process_rss_mb=rss_mb,
        cpu_percent=cpu_pct,
        disk_free_gb=disk_gb,
        logical_cpus=logical,
    )


class ResourceBudgetManager:
    """Evaluates on-demand resource budgets against PerformanceConfig."""

    def __init__(
        self,
        perf_config: PerformanceConfig,
        target_dir: Path | None = None,
    ) -> None:
        self._perf = perf_config
        self._target_dir = target_dir

    def resolve_effective_threads(
        self,
        requested_threads: int | None = None,
        logical_cpus: int | None = None,
    ) -> int:
        cpus = logical_cpus or os.cpu_count() or 1
        req = requested_threads if requested_threads is not None else self._perf.max_cpu_threads
        return max(1, min(req, self._perf.max_cpu_threads, cpus))

    def evaluate_operation(
        self,
        operation: str,
        *,
        estimated_ram_mb: float | None,
        requested_threads: int | None = None,
        required_disk_mb: float = 0.0,
        snapshot: ResourceSnapshot | None = None,
    ) -> AdmissionDecision:
        """Evaluate whether an operation can be admitted under current budgets."""
        snap = snapshot or take_resource_snapshot(self._target_dir)
        eff_threads = self.resolve_effective_threads(requested_threads, snap.logical_cpus)
        reasons: list[str] = []

        if operation not in RECOGNIZED_OPERATIONS:
            return AdmissionDecision(
                decision="REJECTED",
                operation=operation,
                reasons=[f"Unrecognized operation category '{operation}'."],
                effective_cpu_threads=eff_threads,
                snapshot=snap,
            )

        if estimated_ram_mb is None or snap.system_available_ram_mb is None:
            return AdmissionDecision(
                decision="UNKNOWN",
                operation=operation,
                reasons=["Memory estimate or live system RAM availability is unknown."],
                effective_cpu_threads=eff_threads,
                snapshot=snap,
            )

        # Check storage if write budget requested
        if required_disk_mb > 0 and snap.disk_free_gb is not None:
            if (snap.disk_free_gb * 1024.0) < required_disk_mb:
                return AdmissionDecision(
                    decision="REJECTED",
                    operation=operation,
                    reasons=[
                        f"Insufficient free disk space ({snap.disk_free_gb:.2f} GiB) for {required_disk_mb:.0f} MiB write."
                    ],
                    effective_cpu_threads=eff_threads,
                    snapshot=snap,
                )

        # Check hard admission budget
        if estimated_ram_mb > self._perf.memory_hard_limit_mb:
            return AdmissionDecision(
                decision="REJECTED",
                operation=operation,
                reasons=[
                    f"Estimated RAM ({estimated_ram_mb:.0f} MiB) exceeds configured hard admission budget ({self._perf.memory_hard_limit_mb} MiB)."
                ],
                effective_cpu_threads=eff_threads,
                snapshot=snap,
            )

        # Check minimum system available RAM safety reserve
        remaining = snap.system_available_ram_mb - estimated_ram_mb
        if remaining < self._perf.min_system_available_memory_mb:
            return AdmissionDecision(
                decision="DEFERRED",
                operation=operation,
                reasons=[
                    f"Available RAM ({snap.system_available_ram_mb:.0f} MiB) is too low to keep {self._perf.min_system_available_memory_mb} MiB system reserve."
                ],
                effective_cpu_threads=eff_threads,
                snapshot=snap,
            )

        if requested_threads is not None and requested_threads > eff_threads:
            reasons.append(
                f"Requested {requested_threads} threads clamped to {eff_threads}."
            )

        if estimated_ram_mb > self._perf.memory_soft_limit_mb:
            reasons.append(
                f"Estimated RAM ({estimated_ram_mb:.0f} MiB) exceeds soft budget ({self._perf.memory_soft_limit_mb} MiB)."
            )

        decision = "ALLOWED_WITH_WARNING" if reasons else "ALLOWED"
        return AdmissionDecision(
            decision=decision,
            operation=operation,
            reasons=reasons,
            effective_cpu_threads=eff_threads,
            snapshot=snap,
        )
