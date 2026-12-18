"""Tests for exclusive folder creation, original checkpoint, collisions, races, and verification."""

from __future__ import annotations

import os
import threading

import pytest

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOutcome
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


def test_folder_creation_blueprint_checkpoint_and_collision_and_refusals(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True, downloads_write=False, downloads_approved=True)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
        session_id="s-folder",
    )

    # 1. Blueprint checkpoint: files.create_folder(approved_destination)
    target_path = ws.desktop_dir / "Python Projects"
    res = svc.create_folder(str(target_path))
    assert res.outcome == MutationOutcome.FOLDER_CREATED_VERIFIED
    assert res.verified is True
    assert target_path.is_dir()
    assert svc.last_mutation()["receipt"]["operation"] == "create_folder"

    # 2. Duplicate destination refused cleanly without replacing
    dup = svc.create_folder(str(target_path))
    assert dup.outcome == MutationOutcome.DESTINATION_COLLISION
    assert dup.error_code == "DESTINATION_ALREADY_EXISTS"
    assert dup.existing_entry_replaced is False

    # 3. Existing ordinary file collision refused
    f_col = svc.create_folder(root="desktop", name="existing.txt")
    assert f_col.outcome == MutationOutcome.DESTINATION_COLLISION
    assert (ws.desktop_dir / "existing.txt").read_bytes() == b"EXISTING_CONTENT_DO_NOT_OVERWRITE"

    # 4. Outside approved root refused
    with pytest.raises(FileMutationError) as ei_out:
        svc.create_folder(str(ws.outside_dir / "OutsideNew"))
    assert ei_out.value.error_code == "PATH_OUTSIDE_APPROVED_ROOT"
    assert not (ws.outside_dir / "OutsideNew").exists()

    # 5. Read-only approved root denied
    with pytest.raises(FileMutationError) as ei_ro:
        svc.create_folder(str(ws.downloads_dir / "ReadOnlyBlocked"))
    assert ei_ro.value.error_code == "FILE_WRITE_PERMISSION_DENIED"
    assert not (ws.downloads_dir / "ReadOnlyBlocked").exists()


def test_folder_creation_dry_run_cancellation_and_post_preflight_race(tmp_path, monkeypatch) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )

    dry = svc.create_folder(root="desktop", name="DryFolder", dry_run=True)
    assert dry.outcome == MutationOutcome.DRY_RUN_COMPLETED
    assert not (ws.desktop_dir / "DryFolder").exists()

    ev = threading.Event()
    ev.set()
    with pytest.raises(FileMutationError) as ei_c:
        svc.create_folder(root="desktop", name="CancelFolder", cancel_token=ev)
    assert ei_c.value.error_code == "CANCELLED"
    assert not (ws.desktop_dir / "CancelFolder").exists()

    # Simulate another process creating destination right after preflight before os.mkdir!
    from jarvis_lite.tools.file_control.mutations import windows_backend

    real_mkdir = windows_backend.safe_mkdir_exclusive

    def _race_mkdir(dest):
        os.mkdir(dest)  # External racer wins!
        real_mkdir(dest)  # Must raise DESTINATION_ALREADY_EXISTS

    monkeypatch.setattr("jarvis_lite.tools.file_control.mutations.folder_creator.safe_mkdir_exclusive", _race_mkdir)
    with pytest.raises(FileMutationError) as ei_race:
        svc.create_folder(root="desktop", name="RaceDir")
    assert ei_race.value.error_code == "DESTINATION_ALREADY_EXISTS"
