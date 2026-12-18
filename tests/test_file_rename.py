"""Tests for same-parent file renaming, confirmation binding, snapshots, and races."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOutcome
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


def test_file_rename_requires_bound_confirmation_preserves_bytes_and_invalidates_snapshot(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True, documents_write=True)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
        session_id="ren-sess",
    )

    search = svc.find(root="desktop", extension=".txt", sort_by="name_asc")
    assert search.returned_count >= 2
    idx_rename_me = next(m.index for m in search.matches if m.name == "rename_me.txt")

    # Step 1: Without confirmation -> returns CONFIRMATION_REQUIRED with bound token
    conf = svc.rename_file(index=idx_rename_me, new_name="project_renamed")
    assert conf.outcome == MutationOutcome.CONFIRMATION_REQUIRED
    assert conf.confirmation_reference is not None
    assert (ws.desktop_dir / "rename_me.txt").exists()

    # Step 2: Confirm with DIFFERENT target name -> invalidation error
    with pytest.raises(FileMutationError) as ei_tamper:
        svc.rename_file(
            index=idx_rename_me,
            new_name="different.txt",
            confirmation_reference=conf.confirmation_reference,
        )
    assert ei_tamper.value.error_code == "CONFIRMATION_INVALID"

    # Step 3: Fresh confirmation + valid confirm -> verifies identity & extension preservation
    conf2 = svc.rename_file(index=idx_rename_me, new_name="project_renamed")
    done = svc.rename_file(
        index=idx_rename_me,
        new_name="project_renamed",
        confirmation_reference=conf2.confirmation_reference,
    )
    assert done.outcome == MutationOutcome.FILE_RENAMED_VERIFIED
    assert done.verified is True
    assert not (ws.desktop_dir / "rename_me.txt").exists()
    assert (ws.desktop_dir / "project_renamed.txt").read_bytes() == b"RENAME_PAYLOAD_BYTES_123"
    # Affected search snapshot invalidated automatically
    assert svc.search_status()["snapshot"]["active_snapshots"] == 0
    assert svc.last_mutation()["receipt"]["undo_candidate"] is True


def test_rename_collision_case_only_policy_and_stale_snapshot(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True, documents_write=True, allow_case_only=False)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
        session_id="ren-edge",
    )

    # Collision check preserves both existing files
    col = svc.rename_file(root="documents", source_relative_path="report.txt", new_name="project.txt")
    assert col.outcome == MutationOutcome.DESTINATION_COLLISION
    assert (ws.documents_dir / "report.txt").read_bytes() == b"ORIGINAL_REPORT_BYTES"
    assert (ws.documents_dir / "project.txt").read_bytes() == b"EXISTING_PROJECT_BYTES_KEEP_INTACT"

    # Case-only rename rejected conservatively when disabled
    case_col = svc.rename_file(root="documents", source_relative_path="report.txt", new_name="Report.txt")
    assert case_col.outcome == MutationOutcome.DESTINATION_COLLISION
    assert case_col.error_code == "CASE_ONLY_RENAME_UNSUPPORTED"

    # Stale snapshot detection
    svc.find(root="desktop", query="Hindi Notes.txt")
    (ws.desktop_dir / "Hindi Notes.txt").write_bytes(b"MODIFIED_OUTSIDE_AFTER_SEARCH")
    with pytest.raises(FileMutationError) as ei_stale:
        svc.rename_file(index=1, new_name="new_hindi.txt")
    assert ei_stale.value.error_code == "FILE_REFERENCE_STALE"
