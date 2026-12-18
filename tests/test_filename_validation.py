"""Unit tests for strict Windows & Unicode filename validation and extension policy."""

from __future__ import annotations

import pytest

from jarvis_lite.config.schema import FilesMutationsConfig
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.filename_validator import (
    resolve_rename_target_name,
    validate_new_file_name_and_extension,
    validate_single_component_name,
)


@pytest.mark.parametrize(
    "valid_name",
    [
        "Python Projects",
        "notes.txt",
        "मेरी फाइल.txt",
        "राजस्थान Notes.txt",
        "Blender Project 2026",
        "नया प्रोजेक्ट",
        "project_v1-final.md",
    ],
)
def test_valid_english_hindi_and_unicode_names_preserved(valid_name: str) -> None:
    assert validate_single_component_name(valid_name) == valid_name


@pytest.mark.parametrize(
    ("bad_name", "expected_code"),
    [
        ("", "INVALID_FILENAME"),
        ("   ", "INVALID_FILENAME"),
        ("CON", "RESERVED_FILENAME"),
        ("PRN.txt", "RESERVED_FILENAME"),
        ("AUX.md", "RESERVED_FILENAME"),
        ("NUL.txt", "RESERVED_FILENAME"),
        ("COM1.log", "RESERVED_FILENAME"),
        ("LPT9", "RESERVED_FILENAME"),
        ("bad<name.txt", "INVALID_FILENAME"),
        ("bad>name.txt", "INVALID_FILENAME"),
        ('bad"name.txt', "INVALID_FILENAME"),
        ("bad|name.txt", "INVALID_FILENAME"),
        ("bad?name.txt", "INVALID_FILENAME"),
        ("bad*name.txt", "INVALID_FILENAME"),
        ("bad\x00name.txt", "INVALID_FILENAME"),
        ("..", "INVALID_FILENAME"),
        ("sub/folder", "INVALID_FILENAME"),
        (r"sub\folder", "INVALID_FILENAME"),
        ("notes.txt:stream", "INVALID_FILENAME"),
        ("trailing.", "INVALID_FILENAME"),
        ("trailing ", "INVALID_FILENAME"),
        ("a" * 256, "INVALID_FILENAME"),
    ],
)
def test_invalid_or_reserved_windows_names_rejected(bad_name: str, expected_code: str) -> None:
    with pytest.raises(FileMutationError) as ei:
        validate_single_component_name(bad_name)
    assert ei.value.error_code == expected_code


def test_file_extension_allowlist_and_source_opt_in_and_rename_policy() -> None:
    cfg_default = FilesMutationsConfig(enabled=True, allow_source_file_creation=False)
    assert validate_new_file_name_and_extension("notes.txt", cfg_default) == "notes.txt"
    assert validate_new_file_name_and_extension("notes", cfg_default, default_text_extension=".txt") == "notes.txt"
    assert validate_new_file_name_and_extension("notes.txt", cfg_default, default_text_extension=".txt") == "notes.txt"

    # Active/executable/unsupported extensions strictly blocked
    for bad in ("run.exe", "script.bat", "macro.docm", "fake.pdf", "main.py", "extensionless"):
        with pytest.raises(FileMutationError) as ei:
            validate_new_file_name_and_extension(bad, cfg_default)
        assert ei.value.error_code == "UNSUPPORTED_FILE_EXTENSION"

    # Optional source files work ONLY when explicitly enabled
    cfg_src = FilesMutationsConfig(enabled=True, allow_source_file_creation=True)
    assert validate_new_file_name_and_extension("main.py", cfg_src) == "main.py"
    with pytest.raises(FileMutationError):
        validate_new_file_name_and_extension("evil.ps1", cfg_src)

    # Rename extension preservation vs blocked extension change
    preserved, note = resolve_rename_target_name(
        source_name="report.txt",
        requested_new_name="project",
        is_directory=False,
        config=cfg_default,
    )
    assert preserved == "project.txt" and note

    with pytest.raises(FileMutationError) as ei_ext:
        resolve_rename_target_name(
            source_name="report.txt",
            requested_new_name="report.pdf",
            is_directory=False,
            config=cfg_default,
        )
    assert ei_ext.value.error_code == "EXTENSION_CHANGE_NOT_ALLOWED"
