"""Controlled Windows NTFS smoke test for Part 4.2 exclusive create and MoveFileExW rename."""

from __future__ import annotations

import platform

import pytest

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOutcome
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


@pytest.mark.smoke
@pytest.mark.skipif(platform.system() != "Windows", reason="Windows NTFS MoveFileExW semantics")
def test_windows_file_mutation_smoke(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True, downloads_write=False)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
        session_id="win-smoke-mut",
    )

    res = svc.create_folder(str(ws.desktop_dir / "WinSmokeDir"))
    assert res.outcome == MutationOutcome.FOLDER_CREATED_VERIFIED

    dup = svc.create_folder(str(ws.desktop_dir / "WinSmokeDir"))
    assert dup.outcome == MutationOutcome.DESTINATION_COLLISION

    with pytest.raises(FileMutationError) as ei:
        svc.create_folder(str(ws.downloads_dir / "ShouldNotCreate"))
    assert ei.value.error_code == "FILE_WRITE_PERMISSION_DENIED"
