"""Tests for strict separation between Part 4.1 read approval and Part 4.2 write permissions."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOperation
from jarvis_lite.tools.file_control.mutations.write_guard import authorize_root_mutation
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


def test_read_approved_root_cannot_authorize_writes(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(
        desktop_write=True,
        documents_write=False,
        downloads_write=False,
        downloads_approved=True,
    )
    reg = ApprovedRootRegistry(cfg, project_root=tmp_path, known_folder_resolver=ws.known_folder_resolver, home_dir=ws.home_dir)

    # Downloads is read-approved (searchable), so writes must be denied
    for op in (
        MutationOperation.CREATE_FOLDER,
        MutationOperation.CREATE_FILE,
        MutationOperation.RENAME_FILE,
        MutationOperation.RENAME_FOLDER,
    ):
        with pytest.raises(FileMutationError) as ei:
            authorize_root_mutation(
                root_registry=reg,
                files_config=cfg,
                root_name="downloads",
                operation=op,
            )
        assert ei.value.error_code == "FILE_WRITE_PERMISSION_DENIED"

    # Desktop has explicit write permissions granted
    res = authorize_root_mutation(
        root_registry=reg,
        files_config=cfg,
        root_name="desktop",
        operation=MutationOperation.CREATE_FOLDER,
    )
    assert res.allowed is True and res.root.root_id == "desktop"


def test_mutations_disabled_globally_blocks_all_writes(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True, mutations_enabled=False)
    reg = ApprovedRootRegistry(cfg, project_root=tmp_path, known_folder_resolver=ws.known_folder_resolver, home_dir=ws.home_dir)

    with pytest.raises(FileMutationError) as ei:
        authorize_root_mutation(
            root_registry=reg,
            files_config=cfg,
            root_name="desktop",
            operation=MutationOperation.CREATE_FOLDER,
        )
    assert ei.value.error_code == "FILE_WRITE_DISABLED"
