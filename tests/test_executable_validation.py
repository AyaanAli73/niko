"""Unit tests for executable path and argument validation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from jarvis_lite.tools.application_registry.errors import ExecutableValidationError
from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
)
from jarvis_lite.tools.application_registry.validation import (
    validate_executable_target,
    validate_fixed_arguments,
)


def _defn() -> ApplicationDefinition:
    return ApplicationDefinition(
        app_id="notepad",
        display_name="Notepad",
        category=ApplicationCategory.PRODUCTIVITY,
        aliases=("notepad",),
        expected_executable_names=("notepad.exe",),
        expected_process_names=("notepad.exe",),
    )


class TestExecutableValidation(unittest.TestCase):
    def test_valid_executable_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "notepad.exe"
            exe.write_bytes(b"MZ")
            res = validate_executable_target(str(exe), _defn())
            self.assertEqual(res, exe.resolve())

    def test_rejects_relative_unc_scripts_dir_cwd_and_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bat = root / "notepad.bat"
            bat.write_text("echo hi", encoding="utf-8")
            other = root / "evil.exe"
            other.write_bytes(b"MZ")
            exe = root / "notepad.exe"
            exe.write_bytes(b"MZ")

            for bad in (
                "notepad.exe",
                r"\\server\share\notepad.exe",
                "https://example.com/notepad.exe",
                str(root),
                str(bat),
                str(other),
                str(root / "missing.exe"),
            ):
                with self.assertRaises(ExecutableValidationError, msg=bad):
                    validate_executable_target(bad, _defn())

            with self.assertRaises(ExecutableValidationError):
                validate_executable_target(str(exe), _defn(), cwd=root)

    def test_rejects_unsafe_arguments(self) -> None:
        with self.assertRaises(ExecutableValidationError):
            validate_fixed_arguments(("--remote-debugging-port=9222",))
        with self.assertRaises(ExecutableValidationError):
            validate_fixed_arguments(("foo && calc.exe",))


if __name__ == "__main__":
    unittest.main()
