"""Unit tests for safe path resolution."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from jarvis_lite.config.errors import ConfigurationPathError
from jarvis_lite.config.paths import resolve_app_path


class TestConfigPaths(unittest.TestCase):
    def test_paths_with_spaces_and_non_ascii(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ai bot हिंदी ") as tmp:
            base = Path(tmp)
            resolved = resolve_app_path(base, "data/logs", writable=True)
            self.assertEqual(resolved, (base / "data" / "logs").resolve())

    def test_directory_traversal_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with self.assertRaises(ConfigurationPathError):
                resolve_app_path(base, "../../outside", writable=True)

    def test_system_directory_write_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with self.assertRaises(ConfigurationPathError):
                resolve_app_path(base, r"C:\Windows\Temp\bad", allow_absolute=True, writable=True)

    def test_absolute_readonly_model_path_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            model_dir = (base / "external_models").resolve()
            resolved = resolve_app_path(base, str(model_dir), allow_absolute=True, writable=False)
            self.assertEqual(resolved, model_dir)


if __name__ == "__main__":
    unittest.main()
