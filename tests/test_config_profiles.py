"""Unit tests for configuration hardware profile integration."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from jarvis_lite.config.profiles import (
    resolve_hardware_profile,
    validate_saved_hardware_report,
)


class TestConfigProfiles(unittest.TestCase):
    def test_missing_and_stale_saved_hardware_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            prof, warns = validate_saved_hardware_report(missing)
            self.assertIsNone(prof)
            self.assertTrue(warns)

            stale = Path(tmp) / "stale.json"
            old_ts = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
            stale.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "timestamp": old_ts,
                        "profile_recommendation": {"recommended_hardware_profile": "Balanced"},
                    }
                ),
                encoding="utf-8",
            )
            prof2, warns2 = validate_saved_hardware_report(stale, max_age_hours=24.0)
            self.assertEqual(prof2, "balanced")
            self.assertTrue(any("old" in w for w in warns2))

    def test_manual_profile_downgraded_under_high_memory_pressure(self) -> None:
        with patch("jarvis_lite.config.profiles.collect_memory_info") as mock_mem:
            mock_mem.return_value.total_mib = 16384.0
            mock_mem.return_value.available_mib = 1500.0
            mock_mem.return_value.high_memory_pressure = True
            _, eff, _, constraints = resolve_hardware_profile("enhanced")
        self.assertEqual(eff, "balanced")
        self.assertTrue(any("Downgraded" in c for c in constraints))


if __name__ == "__main__":
    unittest.main()
