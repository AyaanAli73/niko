"""Unit tests for scripts.foundation_quality_gate classification and reporting."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.foundation_quality_gate import (
    GateResult,
    QualityReport,
    _parse_pytest_summary,
    classify_readiness,
    save_quality_reports,
)


def _gate(gid: str, status: str, required: bool = True) -> GateResult:
    return GateResult(
        gate_id=gid,
        display_name=gid,
        required=required,
        status=status,
        duration_ms=1.0,
        summary=status,
    )


class TestFoundationQualityGate(unittest.TestCase):
    def test_all_mandatory_passing_returns_ready(self) -> None:
        status, ready, code = classify_readiness([_gate("g1", "PASS"), _gate("g2", "PASS")])
        self.assertEqual((status, ready, code), ("READY", True, 0))

    def test_advisory_warning_returns_ready_with_warnings(self) -> None:
        status, ready, code = classify_readiness(
            [_gate("g1", "PASS"), _gate("g2", "WARNING", required=False)]
        )
        self.assertEqual((status, ready, code), ("READY_WITH_WARNINGS", True, 0))

    def test_mandatory_failure_returns_not_ready(self) -> None:
        status, ready, code = classify_readiness([_gate("g1", "PASS"), _gate("g2", "FAIL")])
        self.assertEqual((status, ready, code), ("NOT_READY", False, 1))

    def test_mandatory_skipped_returns_verification_pending(self) -> None:
        status, ready, code = classify_readiness([_gate("g1", "PASS"), _gate("g2", "SKIPPED")])
        self.assertEqual((status, ready, code), ("VERIFICATION_PENDING", False, 3))

    def test_optional_skipped_still_ready(self) -> None:
        status, ready, code = classify_readiness(
            [_gate("g1", "PASS"), _gate("g2", "SKIPPED", required=False)]
        )
        self.assertEqual((status, ready, code), ("READY", True, 0))

    def test_collision_safe_report_saving(self) -> None:
        report = QualityReport(
            schema_version=1,
            project="JARVIS Lite",
            phase="01",
            part="1.5",
            timestamp="2026-12-10T10:00:00+00:00",
            python={"version": "3.14.4"},
            platform={"system": "Windows"},
            overall_status="READY",
            phase_02_ready=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            j1, t1 = save_quality_reports(report, out)
            j2, t2 = save_quality_reports(report, out)
            self.assertNotEqual(j1, j2)
            self.assertNotEqual(t1, t2)
            json.loads(j1.read_text(encoding="utf-8"))

    def test_parse_pytest_summary_counts(self) -> None:
        sample = "======================= 125 passed, 1 skipped in 90.0s ======================="
        parsed = _parse_pytest_summary(sample)
        self.assertEqual(parsed["passed"], 125)
        self.assertEqual(parsed["skipped"], 1)
        self.assertEqual(parsed["collected"], 126)


if __name__ == "__main__":
    unittest.main()
