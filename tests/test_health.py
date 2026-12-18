"""Unit tests for health diagnostics and doctor/check_config CLIs."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis_lite.core.health import run_health_check
from scripts.check_config import main as check_config_main
from scripts.doctor import main as doctor_main


class TestHealthAndCLIs(unittest.TestCase):
    def test_healthy_foundation_and_unimplemented_future_components(self) -> None:
        report = run_health_check()
        self.assertTrue(report.foundation_ready)
        parsed = json.loads(report.to_json())
        self.assertEqual(parsed["schema_version"], "1.0")
        future = [c for c in report.components if not c.implemented]
        self.assertTrue(len(future) >= 5)
        self.assertTrue(all(c.status == "NOT_IMPLEMENTED" for c in future))

    def test_missing_psutil_marks_unhealthy(self) -> None:
        with patch("jarvis_lite.core.health.importlib.util.find_spec", return_value=None):
            report = run_health_check()
        self.assertFalse(report.foundation_ready)
        self.assertEqual(report.overall_status, "UNHEALTHY")

    def test_invalid_config_marks_unhealthy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "config"
            cfg_dir.mkdir()
            (cfg_dir / "config.toml").write_text("bad = [toml", encoding="utf-8")
            report = run_health_check(project_root=Path(tmp))
        self.assertFalse(report.foundation_ready)
        self.assertEqual(report.configuration_status, "invalid")

    def test_cli_exit_codes(self) -> None:
        self.assertEqual(check_config_main(["--validate", "--json"]), 0)
        self.assertEqual(doctor_main(["--json"]), 0)


if __name__ == "__main__":
    unittest.main()
