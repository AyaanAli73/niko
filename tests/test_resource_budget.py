"""Unit tests for ResourceBudgetManager."""

from __future__ import annotations

import unittest

from jarvis_lite.config.schema import PerformanceConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager, ResourceSnapshot


def _perf(soft: int = 768, hard: int = 1280, reserve: int = 768, threads: int = 2) -> PerformanceConfig:
    return PerformanceConfig(
        profile="balanced",
        max_cpu_threads=threads,
        max_heavy_workers=1,
        memory_soft_limit_mb=soft,
        memory_hard_limit_mb=hard,
        min_system_available_memory_mb=reserve,
        load_models_on_demand=True,
        unload_idle_models=True,
        model_idle_timeout_seconds=120,
        continuous_screen_polling=False,
    )


def _snap(avail_mb: float | None = 4096.0, disk_gb: float | None = 50.0, cpus: int = 8) -> ResourceSnapshot:
    return ResourceSnapshot(
        system_total_ram_mb=16384.0,
        system_available_ram_mb=avail_mb,
        process_rss_mb=50.0,
        cpu_percent=10.0,
        disk_free_gb=disk_gb,
        logical_cpus=cpus,
    )


class TestResourceBudget(unittest.TestCase):
    def test_allowed_and_thread_clamping(self) -> None:
        mgr = ResourceBudgetManager(_perf(threads=2))
        dec = mgr.evaluate_operation(
            "local_llm",
            estimated_ram_mb=512.0,
            requested_threads=8,
            snapshot=_snap(),
        )
        self.assertEqual(dec.decision, "ALLOWED_WITH_WARNING")
        self.assertEqual(dec.effective_cpu_threads, 2)

    def test_rejected_over_hard_budget(self) -> None:
        mgr = ResourceBudgetManager(_perf(hard=1280))
        dec = mgr.evaluate_operation("local_llm", estimated_ram_mb=2048.0, snapshot=_snap())
        self.assertEqual(dec.decision, "REJECTED")

    def test_deferred_low_system_ram(self) -> None:
        mgr = ResourceBudgetManager(_perf(reserve=1024))
        dec = mgr.evaluate_operation("local_llm", estimated_ram_mb=600.0, snapshot=_snap(avail_mb=1200.0))
        self.assertEqual(dec.decision, "DEFERRED")

    def test_unknown_ram_estimate(self) -> None:
        mgr = ResourceBudgetManager(_perf())
        dec = mgr.evaluate_operation("ocr", estimated_ram_mb=None, snapshot=_snap())
        self.assertEqual(dec.decision, "UNKNOWN")

    def test_insufficient_disk_space_rejected(self) -> None:
        mgr = ResourceBudgetManager(_perf())
        dec = mgr.evaluate_operation(
            "command_processing",
            estimated_ram_mb=50.0,
            required_disk_mb=2048.0,
            snapshot=_snap(disk_gb=0.5),
        )
        self.assertEqual(dec.decision, "REJECTED")


if __name__ == "__main__":
    unittest.main()
