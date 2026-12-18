"""Unit tests for centralized project metadata."""

from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

from jarvis_lite import project_info


class TestProjectMetadata(unittest.TestCase):
    def test_valid_metadata(self) -> None:
        self.assertEqual(project_info.APP_NAME, "JARVIS Lite")
        self.assertEqual(project_info.PROJECT_ID, "jarvis-lite")
        self.assertEqual(project_info.REQUIRED_PYTHON, (3, 14))

    def test_version_matches_pyproject(self) -> None:
        pyproject_path = Path("pyproject.toml")
        self.assertTrue(pyproject_path.is_file())
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        self.assertEqual(data["project"]["version"], project_info.VERSION)


if __name__ == "__main__":
    unittest.main()
