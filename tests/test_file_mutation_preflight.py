"""Tests for read-only mutation preflight planning and identity/collision inspection."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOperation
from jarvis_lite.tools.file_control.mutations.preflight import (
    run_creation_preflight,
    run_rename_preflight,
)
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


def test_preflight_is_read_only_and_reports_collisions_and_confirmation(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True, documents_write=True)
    reg = ApprovedRootRegistry(cfg, project_root=tmp_path, known_folder_resolver=ws.known_folder_resolver, home_dir=ws.home_dir)

    pre_ok = run_creation_preflight(
        request_id="r1",
        operation=MutationOperation.CREATE_FOLDER,
        root_name="desktop",
        relative_parent="",
        name="BrandNewFolder",
        files_config=cfg,
        root_registry=reg,
        project_root=tmp_path,
    )
    assert pre_ok.eligible is True
    assert pre_ok.collision_detected is False
    assert pre_ok.parent_identity is not None
    assert not (ws.desktop_dir / "BrandNewFolder").exists()

    pre_col = run_creation_preflight(
        request_id="r2",
        operation=MutationOperation.CREATE_FILE,
        root_name="desktop",
        relative_parent="",
        name="EXISTING.TXT",
        files_config=cfg,
        root_registry=reg,
        project_root=tmp_path,
    )
    assert pre_col.eligible is False
    assert pre_col.collision_detected is True
    assert pre_col.error_code in {"DESTINATION_COLLISION", "DESTINATION_ALREADY_EXISTS"}

    pre_ren = run_rename_preflight(
        request_id="r3",
        operation=MutationOperation.RENAME_FOLDER,
        root_name="desktop",
        source_relative_path="Old Project",
        source_reference="path:Old Project",
        new_name="Renamed Project",
        expected_entry_type="directory",
        files_config=cfg,
        root_registry=reg,
        project_root=tmp_path,
    )
    assert pre_ren.eligible is True
    assert pre_ren.nonempty_folder is True
    assert pre_ren.confirmation_required is True
    assert (ws.desktop_dir / "Old Project").exists()


def test_preflight_blocks_missing_parent_and_cross_directory_rename(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True)
    reg = ApprovedRootRegistry(cfg, project_root=tmp_path, known_folder_resolver=ws.known_folder_resolver, home_dir=ws.home_dir)

    with pytest.raises(FileMutationError) as ei_parent:
        run_creation_preflight(
            request_id="r4",
            operation=MutationOperation.CREATE_FILE,
            root_name="desktop",
            relative_parent="NonExistentSubdir",
            name="notes.txt",
            files_config=cfg,
            root_registry=reg,
            project_root=tmp_path,
        )
    assert ei_parent.value.error_code == "PARENT_DIRECTORY_NOT_FOUND"

    with pytest.raises(FileMutationError) as ei_cross:
        run_rename_preflight(
            request_id="r5",
            operation=MutationOperation.RENAME_FILE,
            root_name="desktop",
            source_relative_path="rename_me.txt",
            source_reference="path:rename_me.txt",
            new_name=r"Old Project\moved.txt",
            expected_entry_type="file",
            files_config=cfg,
            root_registry=reg,
            project_root=tmp_path,
        )
    assert ei_cross.value.error_code == "CROSS_DIRECTORY_MOVE_UNSUPPORTED"
