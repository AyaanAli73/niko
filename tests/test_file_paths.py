"""Security unit tests for Windows path syntax, traversal, containment, and protected dirs."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.path_validator import (
    is_within_root,
    validate_approved_subpath,
    validate_custom_root_candidate,
    validate_raw_path_syntax,
)
from jarvis_lite.tools.file_control.protected_paths import is_drive_root, is_protected_path


@pytest.mark.parametrize(
    "bad_input",
    [
        "",
        "   ",
        r"..\..\Windows\System32",
        r"Downloads\..\..\Windows",
        r"C:relative.txt",
        r"\\server\share\secret.pdf",
        r"\\?\C:\Windows\win.ini",
        r"\\.\PhysicalDrive0",
        "//server/share/foo",
        "report.pdf:Zone.Identifier",
        r"C:\Approved\file.txt:hidden_stream",
        "bad\x00file.txt",
        "CON",
        "NUL.txt",
        "COM1.log",
        "file?.txt",
        "file*.pdf",
        "trailing_dot.",
        "trailing_space ",
    ],
)
def test_validate_raw_path_syntax_rejects_dangerous_inputs(bad_input: str) -> None:
    with pytest.raises(FileControlError):
        validate_raw_path_syntax(bad_input)


def test_component_aware_containment_blocks_sibling_prefix(tmp_path) -> None:
    approved = tmp_path / "Approved"
    sibling = tmp_path / "Approved_Outside"
    approved.mkdir()
    sibling.mkdir()
    assert is_within_root(approved / "sub" / "a.pdf", approved) is True
    assert is_within_root(sibling / "secret.pdf", approved) is False
    assert is_within_root(sibling, approved) is False


def test_validate_approved_subpath_blocks_escape(tmp_path) -> None:
    root = tmp_path / "Downloads"
    sub = root / "Reports"
    sub.mkdir(parents=True)
    ok = validate_approved_subpath(root, "Reports")
    assert ok == sub
    with pytest.raises(FileControlError) as ei:
        validate_approved_subpath(root, r"..\Desktop")
    assert ei.value.error_code in {"PATH_TRAVERSAL_BLOCKED", "PATH_OUTSIDE_APPROVED_ROOTS"}


@pytest.mark.parametrize(
    "protected_subpath",
    [
        r"C:\Windows",
        r"C:\Windows\System32",
        r"C:\Program Files",
        r"C:\ProgramData",
        r"C:\Users",
    ],
)
def test_protected_system_paths_blocked(protected_subpath: str) -> None:
    from pathlib import Path

    blocked, reason = is_protected_path(Path(protected_subpath))
    assert blocked is True
    assert reason


def test_drive_root_and_workspace_private_dirs_blocked(tmp_path) -> None:
    from pathlib import Path

    assert is_drive_root(Path("C:\\")) is True
    with pytest.raises(FileControlError):
        validate_custom_root_candidate("C:\\")

    ws_priv = tmp_path / "config" / "config.toml"
    ws_priv.parent.mkdir(parents=True)
    blocked, _ = is_protected_path(ws_priv, project_root=tmp_path)
    assert blocked is True

    cred = tmp_path / "Custom" / ".ssh" / "id_rsa"
    cred.parent.mkdir(parents=True)
    blocked_ssh, _ = is_protected_path(cred)
    assert blocked_ssh is True
