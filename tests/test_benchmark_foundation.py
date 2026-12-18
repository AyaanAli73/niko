"""Unit tests for scripts.benchmark_foundation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.benchmark_foundation import (
    compute_latency_stats,
    measure_directory_bytes,
    save_benchmark_report,
)
from scripts.benchmark_foundation import (
    main as bench_main,
)


class TestBenchmarkFoundation(unittest.TestCase):
    def test_latency_stats_and_insufficient_samples(self) -> None:
        empty = compute_latency_stats([])
        self.assertEqual(empty["count"], 0)
        self.assertIsNone(empty["p95_ms"])

        small = compute_latency_stats([1.0, 2.0, 3.0])
        self.assertEqual(small["count"], 3)
        self.assertIsNone(small["p95_ms"])

        enough = compute_latency_stats([1.0, 2.0, 3.0, 4.0, 5.0])
        self.assertEqual(enough["p95_ms"], 5.0)

    def test_storage_measurement_and_collision_safe_save(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("hello", encoding="utf-8")
            self.assertEqual(measure_directory_bytes(root), 5)
            self.assertIsNone(measure_directory_bytes(root / "missing"))

            p1 = save_benchmark_report({"k": 1}, root / "out")
            self.assertTrue(p1.is_file())
            json.loads(p1.read_text(encoding="utf-8"))

    def test_invalid_iterations_rejected(self) -> None:
        self.assertEqual(bench_main(["--iterations", "0"]), 2)
        self.assertEqual(bench_main(["--iterations", "100"]), 2)


if __name__ == "__main__":
    unittest.main()
