"""Unit tests for ApplicationDiscoverer, Registry reader, and TTL cache."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis_lite.tools.application_registry.discovery import ApplicationDiscoverer
from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
    DiscoveryAvailability,
)


def _defn(enabled: bool = True) -> ApplicationDefinition:
    return ApplicationDefinition(
        app_id="sample_app",
        display_name="Sample App",
        category=ApplicationCategory.PRODUCTIVITY,
        aliases=("sample",),
        expected_executable_names=("sample.exe",),
        expected_process_names=("sample.exe",),
        app_paths_keys=("sample.exe",),
        enabled=enabled,
    )


class TestApplicationDiscovery(unittest.TestCase):
    def test_registry_discovery_and_ttl_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "sample.exe"
            exe.write_bytes(b"MZ")
            calls = 0
            now = 100.0

            def fake_reg(_key: str) -> str:
                nonlocal calls
                calls += 1
                return str(exe)

            disc = ApplicationDiscoverer(
                registry_reader=fake_reg,
                cache_enabled=True,
                cache_ttl_seconds=60,
                clock_fn=lambda: now,
            )
            with patch("jarvis_lite.tools.application_registry.discovery.platform.system", return_value="Windows"):
                r1 = disc.discover(_defn())
                r2 = disc.discover(_defn())
                self.assertEqual(r1.availability, DiscoveryAvailability.AVAILABLE)
                self.assertEqual(r2.availability, DiscoveryAvailability.AVAILABLE)
                self.assertEqual(calls, 1)

                now = 200.0  # Expired cache
                disc.discover(_defn())
                self.assertEqual(calls, 2)

                disc.discover(_defn(), force_refresh=True)
                self.assertEqual(calls, 3)

    def test_disabled_and_unsupported_platform(self) -> None:
        disc = ApplicationDiscoverer(registry_reader=lambda _: None)
        self.assertEqual(disc.discover(_defn(enabled=False)).availability, DiscoveryAvailability.DISABLED)
        with patch("jarvis_lite.tools.application_registry.discovery.platform.system", return_value="Linux"):
            self.assertEqual(disc.discover(_defn()).availability, DiscoveryAvailability.UNSUPPORTED)


if __name__ == "__main__":
    unittest.main()
