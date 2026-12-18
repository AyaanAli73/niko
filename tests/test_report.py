"""Unit tests for report serialization, collision handling, and privacy filtering."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from diagnostics.report import (
    HardwareAuditReport,
    build_unique_report_paths,
    sanitize_text,
)


def _sample_report(warnings: list[str] | None = None) -> HardwareAuditReport:
    return HardwareAuditReport(
        timestamp="2026-12-10T10:00:00+00:00",
        audit_status="completed",
        scenario="idle",
        system={"os_name": "Windows", "windows_build": None},
        cpu={"model_name": None, "avx_support": "unknown"},
        memory={"total_mib": None, "available_mib": None},
        storage={"project_drive": "D:", "project_free_gib": 50.0},
        graphics=[{"name": "unknown", "vram_mib": None}],
        audio={"enumeration_status": "unavailable"},
        prerequisites={"items": []},
        baseline={"sample_count": 5},
        compatibility={"overall_status": "PASS"},
        profile_recommendation={"recommended_hardware_profile": "Balanced"},
        warnings=warnings or [],
        errors=[],
    )


class TestReport(unittest.TestCase):
    def test_json_serialization_and_unknown_fields(self) -> None:
        report = _sample_report()
        raw = report.to_json()
        parsed = json.loads(raw)
        self.assertEqual(parsed["schema_version"], "1.0")
        self.assertIsNone(parsed["system"]["windows_build"])
        self.assertEqual(parsed["cpu"]["avx_support"], "unknown")

    def test_filename_collision_handling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            fixed_dt = datetime(2026, 12, 10, 12, 0, 0)
            p1_json, p1_txt = build_unique_report_paths(out, now=fixed_dt)
            p1_json.write_text("{}", encoding="utf-8")
            p2_json, p2_txt = build_unique_report_paths(out, now=fixed_dt)
            self.assertNotEqual(p1_json, p2_json)
            self.assertNotEqual(p1_txt, p2_txt)
            self.assertTrue(p2_json.name.endswith("_1.json"))

    def test_report_privacy_filtering(self) -> None:
        leaked = r"Error reading C:\Users\AyaanAli\Documents\secret.txt"
        sanitized = sanitize_text(leaked)
        self.assertNotIn("AyaanAli", sanitized)
        self.assertIn(r"C:\Users\<user>", sanitized)

        report = _sample_report(warnings=[leaked])
        parsed = json.loads(report.to_json())
        self.assertNotIn("AyaanAli", parsed["warnings"][0])


if __name__ == "__main__":
    unittest.main()
