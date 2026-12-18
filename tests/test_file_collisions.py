"""Tests for CollisionDetector covering existing files, dirs, broken symlinks, and case collisions."""

from __future__ import annotations

import os
import platform

import pytest

from jarvis_lite.tools.file_control.mutations.collision_detector import CollisionDetector
from jarvis_lite.tools.file_control.mutations.windows_backend import safe_rename_no_replace


def test_collision_detector_catches_case_and_broken_symlink(tmp_path) -> None:
    d = tmp_path / "root"
    d.mkdir()
    (d / "Notes.txt").write_bytes(b"KEEP")

    c1 = CollisionDetector.check_destination(
        parent_dir=d,
        destination_path=d / "notes.txt",
        requested_name="notes.txt",
    )
    assert c1.collision_detected is True
    assert c1.error_code in {"DESTINATION_ALREADY_EXISTS", "DESTINATION_COLLISION"}

    # Broken symlink must still count as occupied!
    broken = d / "broken_link.txt"
    try:
        os.symlink(tmp_path / "missing_target.txt", broken)
        c_link = CollisionDetector.check_destination(
            parent_dir=d,
            destination_path=broken,
            requested_name="broken_link.txt",
        )
        assert c_link.collision_detected is True
        assert c_link.existing_entry_type == "reparse_point"
    except OSError:
        pass


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows MoveFileExW semantics")
def test_movefileexw_zero_flags_never_replaces_existing_file(tmp_path) -> None:
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_bytes(b"SRC_DATA")
    dst.write_bytes(b"DST_DATA_PROTECTED")

    from jarvis_lite.tools.file_control.mutations.errors import FileMutationError

    with pytest.raises(FileMutationError) as ei:
        safe_rename_no_replace(src, dst)
    assert ei.value.error_code == "DESTINATION_ALREADY_EXISTS"
    assert src.read_bytes() == b"SRC_DATA"
    assert dst.read_bytes() == b"DST_DATA_PROTECTED"
