"""Unit tests for scripts.verify_environment."""

from __future__ import annotations

import json
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.verify_environment import main as verify_main
from scripts.verify_environment import run_environment_verification


class TestVerifyEnvironment(unittest.TestCase):
    def test_supported_python_and_64bit(self) -> None:
        fake_ver = SimpleNamespace(major=3, minor=14, micro=4)
        with patch.object(sys, "version_info", fake_ver), patch(
            "scripts.verify_environment.platform.python_version", return_value="3.14.4"
        ), patch("scripts.verify_environment.struct.calcsize", return_value=8), patch(
            "scripts.verify_environment.platform.system", return_value="Windows"
        ), patch("scripts.verify_environment.platform.machine", return_value="AMD64"), patch(
            "scripts.verify_environment._pkg_version", return_value="5.9.8"
        ):
            report = run_environment_verification(project_root=Path.cwd())

        py_check = next(c for c in report.checks if c.identifier == "python_version")
        arch_check = next(c for c in report.checks if c.identifier == "python_arch")
        self.assertEqual(py_check.status, "PASS")
        self.assertEqual(arch_check.status, "PASS")

    def test_unsupported_python_and_32bit(self) -> None:
        fake_ver = SimpleNamespace(major=3, minor=9, micro=0)
        with patch.object(sys, "version_info", fake_ver), patch(
            "scripts.verify_environment.platform.python_version", return_value="3.9.0"
        ), patch("scripts.verify_environment.struct.calcsize", return_value=4):
            report = run_environment_verification(project_root=Path.cwd())

        py_check = next(c for c in report.checks if c.identifier == "python_version")
        arch_check = next(c for c in report.checks if c.identifier == "python_arch")
        self.assertEqual(py_check.status, "FAILED")
        self.assertEqual(arch_check.status, "FAILED")
        self.assertEqual(report.readiness, "unsupported_interpreter")

    def test_missing_required_package_psutil(self) -> None:
        with patch("scripts.verify_environment._pkg_version", return_value=None):
            report = run_environment_verification(project_root=Path.cwd())
        psutil_check = next(c for c in report.checks if c.identifier == "pkg_psutil")
        self.assertEqual(psutil_check.status, "FAILED")

    def test_missing_project_file_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = run_environment_verification(project_root=Path(tmp))
        struct_check = next(c for c in report.checks if c.identifier == "project_structure")
        self.assertEqual(struct_check.status, "FAILED")

    def test_json_output_and_exit_code(self) -> None:
        with patch("scripts.verify_environment.run_environment_verification") as mock_run:
            mock_run.return_value.errors = ["Missing psutil"]
            mock_run.return_value.to_json.return_value = json.dumps({"readiness": "incomplete_setup"})
            code = verify_main(["--json"])
        self.assertEqual(code, 1)

    def test_bootstrap_checkonly_detects_python_314(self) -> None:
        if platform.system() != "Windows":
            self.skipTest("PowerShell bootstrap test is Windows-only.")
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-File",
                str(Path("scripts/bootstrap.ps1")),
                "-CheckOnly",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertNotIn("NativeCommandError", proc.stderr)
        self.assertIn("[PASS] Python 3.14 x64 detected", proc.stdout)

    def test_bootstrap_invalid_python_path_exits_cleanly(self) -> None:
        if platform.system() != "Windows":
            self.skipTest("PowerShell bootstrap test is Windows-only.")
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-File",
                str(Path("scripts/bootstrap.ps1")),
                "-CheckOnly",
                "-PythonPath",
                "C:\\nonexistent\\python.exe",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn("NativeCommandError", proc.stderr)
        self.assertIn("[FAILED]", proc.stdout)


if __name__ == "__main__":
    unittest.main()
