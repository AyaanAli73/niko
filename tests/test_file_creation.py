"""Tests for exclusive zero-byte text & optional source file creation without overwrites."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOutcome
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


def test_exclusive_empty_file_creation_and_hindi_and_source_opt_in(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True, documents_write=True, allow_source=False)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )

    f1 = svc.create_file(root="documents", name="notes.txt")
    assert f1.outcome == MutationOutcome.FILE_CREATED_VERIFIED
    assert (ws.documents_dir / "notes.txt").stat().st_size == 0

    f_hi = svc.create_file(root="desktop", name="मेरी फाइल", default_text_extension=".txt")
    assert f_hi.outcome == MutationOutcome.FILE_CREATED_VERIFIED
    assert (ws.desktop_dir / "मेरी फाइल.txt").is_file()

    # Optional source file refused when disabled
    with pytest.raises(FileMutationError) as ei_src:
        svc.create_file(root="desktop", relative_parent="Empty Project", name="main.py")
    assert ei_src.value.error_code == "UNSUPPORTED_FILE_EXTENSION"

    # Optional source file succeeds when enabled (inside existing subdir)
    cfg_src = build_test_files_config(desktop_write=True, allow_source=True)
    svc_src = FileToolService(
        files_config=cfg_src,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )
    py_res = svc_src.create_file(root="desktop", relative_parent="Empty Project", name="main.py")
    assert py_res.outcome == MutationOutcome.FILE_CREATED_VERIFIED
    assert (ws.desktop_dir / "Empty Project" / "main.py").stat().st_size == 0


def test_duplicate_file_creation_never_truncates_existing_bytes(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )
    existing = ws.desktop_dir / "existing.txt"
    orig_bytes = existing.read_bytes()

    dup = svc.create_file(root="desktop", name="existing.txt")
    assert dup.outcome == MutationOutcome.DESTINATION_COLLISION
    assert existing.read_bytes() == orig_bytes

    dup_dir = svc.create_file(root="desktop", name="Empty Project", default_text_extension=".txt")
    # Note Empty Project + .txt creates 'Empty Project.txt', whereas creating extensionless conflicts with validation
    assert dup_dir.outcome == MutationOutcome.FILE_CREATED_VERIFIED
    with pytest.raises(FileMutationError) as ei_extless:
        svc.create_file(root="desktop", name="Old Project", default_text_extension=None)
    assert ei_extless.value.error_code == "UNSUPPORTED_FILE_EXTENSION"
