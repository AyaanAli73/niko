"""Tests for safe empty/nonempty folder renaming, nested-root guard, and child preservation."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOutcome
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


def test_folder_rename_empty_and_nonempty_and_guards(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True, documents_write=True)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
        session_id="fld-ren",
    )

    # 1. Empty folder rename with confirmation
    c1 = svc.rename_folder(root="desktop", source_relative_path="Empty Project", new_name="Renamed Empty")
    assert c1.outcome == MutationOutcome.CONFIRMATION_REQUIRED
    r1 = svc.rename_folder(
        root="desktop",
        source_relative_path="Empty Project",
        new_name="Renamed Empty",
        confirmation_reference=c1.confirmation_reference,
    )
    assert r1.outcome == MutationOutcome.FOLDER_RENAMED_VERIFIED
    assert (ws.desktop_dir / "Renamed Empty").is_dir()

    # 2. Nonempty folder rename preserves contained child file
    c2 = svc.rename_folder(root="desktop", source_relative_path="Old Project", new_name="New Project")
    assert c2.outcome == MutationOutcome.CONFIRMATION_REQUIRED
    assert c2.preflight["nonempty_folder"] is True
    r2 = svc.rename_folder(
        root="desktop",
        source_relative_path="Old Project",
        new_name="New Project",
        confirmation_reference=c2.confirmation_reference,
    )
    assert r2.outcome == MutationOutcome.FOLDER_RENAMED_VERIFIED
    assert (ws.desktop_dir / "New Project" / "readme.md").read_bytes() == b"# Old Project\n"

    # 3. Existing destination folder must NEVER be merged or overwritten
    col = svc.rename_folder(root="desktop", source_relative_path="New Project", new_name="Existing Project")
    assert col.outcome == MutationOutcome.DESTINATION_COLLISION
    assert (ws.desktop_dir / "New Project" / "readme.md").exists()

    # 4. Approved root itself cannot be renamed
    with pytest.raises(FileMutationError) as ei_root:
        svc.rename_folder(root="desktop", source_relative_path=".", new_name="HackedDesktop")
    assert ei_root.value.error_code == "ROOT_MUTATION_FORBIDDEN"
