"""Tests for post-operation verification, partial execution, and identity mismatch handling."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOutcome
from jarvis_lite.tools.file_control.mutations.verification import MutationVerificationReport
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


def test_partial_or_unverified_mutation_reported_accurately_without_retry(tmp_path, monkeypatch) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
        session_id="ver-sess",
    )

    # Simulate verification returning UNVERIFIED after exclusive creation submitted
    monkeypatch.setattr(
        "jarvis_lite.tools.file_control.mutations.file_creator.verify_created_empty_file",
        lambda **_: MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=True,
            source_removed=None,
            identity_matched=False,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=("Simulated readback stall",),
            message="File created, but final metadata verification stalled.",
        ),
    )

    res = svc.create_file(root="desktop", name="unverified_test.txt")
    assert res.outcome == MutationOutcome.MUTATION_SUBMITTED_UNVERIFIED
    assert res.verified is False
    assert res.side_effect_possible is True
    assert res.receipt is not None
    assert res.receipt.verification_status == "UNVERIFIED"
    # Must NEVER delete created file automatically on partial verification
    assert (ws.desktop_dir / "unverified_test.txt").exists()


def test_parent_identity_change_aborts_before_mutation(tmp_path, monkeypatch) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg = build_test_files_config(desktop_write=True)
    svc = FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )

    from jarvis_lite.tools.file_control.mutations import destination_resolver

    real_inspect = destination_resolver.inspect_object_identity
    calls = {"n": 0}

    def _changed_parent(path, **kw):
        ident, st = real_inspect(path, **kw)
        calls["n"] += 1
        if calls["n"] >= 1:
            from dataclasses import replace

            ident = replace(ident, file_index=(ident.file_index or 100) + 999999)
        return ident, st

    monkeypatch.setattr("jarvis_lite.tools.file_control.mutations.folder_creator.inspect_object_identity", _changed_parent)
    with pytest.raises(FileMutationError) as ei:
        svc.create_folder(root="desktop", name="AbortOnParentSwap")
    assert ei.value.error_code == "PARENT_IDENTITY_CHANGED"
    assert not (ws.desktop_dir / "AbortOnParentSwap").exists()
