"""Unit tests for audit orchestration and CLI argument validation."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from diagnostics.audit import run_hardware_audit
from scripts.hardware_audit import main as cli_main


class TestAuditAndCLI(unittest.TestCase):
    def test_individual_detector_failure_isolation(self) -> None:
        with patch(
            "diagnostics.audit.collect_gpu_info",
            side_effect=RuntimeError("GPU WMI crash"),
        ), patch(
            "diagnostics.audit.collect_audio_devices",
            side_effect=RuntimeError("Audio service down"),
        ), patch(
            "diagnostics.audit.run_baseline_sampling"
        ) as mock_baseline:
            mock_baseline.return_value.to_dict.return_value = {"sample_count": 1}
            mock_baseline.return_value.min_available_ram_mib = 4096.0
            mock_baseline.return_value.memory_pressure = "normal"

            report = run_hardware_audit(sample_seconds=1.0, scenario="idle")

        self.assertEqual(report.audit_status, "completed")
        self.assertTrue(any("GPU detection failed" in w for w in report.warnings))
        self.assertTrue(any("Audio device enumeration failed" in w for w in report.warnings))

    def test_invalid_sampling_duration_returns_exit_code_2(self) -> None:
        exit_code = cli_main(["--sample-seconds", "0"])
        self.assertEqual(exit_code, 2)

        exit_code_high = cli_main(["--sample-seconds", "999"])
        self.assertEqual(exit_code_high, 2)


if __name__ == "__main__":
    unittest.main()
