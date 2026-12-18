"""Tests for Part 4.4 document target resolution, eligibility, and snapshot/context invalidation."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import SelectionSource
from tests.fixtures.documents.fixture_builder import build_document_sandbox


def test_single_mechanism_enforcement_rejects_mixed_or_missing_selectors(tmp_path: Path) -> None:
    sb = build_document_sandbox(tmp_path)
    resolver = sb.service.target_resolver

    with pytest.raises(DocumentControlError) as exc_none:
        resolver.resolve(operation="open")
    assert exc_none.value.error_code == "DOCUMENT_CONTEXT_NOT_FOUND"

    with pytest.raises(DocumentControlError) as exc_mixed:
        resolver.resolve(
            operation="open",
            root="downloads",
            relative_path="sample_text.pdf",
            index=1,
        )
    assert exc_mixed.value.error_code == "DOCUMENT_AMBIGUOUS"

    with pytest.raises(DocumentControlError) as exc_partial:
        resolver.resolve(operation="open", root="downloads")
    assert exc_partial.value.error_code == "DOCUMENT_CONTEXT_NOT_FOUND"


def test_resolve_via_files_find_snapshot_index_and_file_id(tmp_path: Path) -> None:
    sb = build_document_sandbox(tmp_path)
    summary = sb.service._files.find(root="downloads", extension=".pdf")
    assert len(summary.matches) >= 2
    first_match = summary.matches[0]

    by_idx = sb.service.target_resolver.resolve(operation="open", index=1, snapshot_id=summary.snapshot_id)
    assert by_idx.selection_source == SelectionSource.FILE_SEARCH_RESULT
    assert by_idx.relative_path == first_match.relative_path

    # Populate temporary session document_id via get_metadata, then resolve back via file_id
    meta = sb.service.get_metadata(index=1, snapshot_id=summary.snapshot_id)
    assert isinstance(meta, object)
    by_fid = sb.service.target_resolver.resolve(operation="metadata", file_id=meta.document_id)  # type: ignore[union-attr]
    assert by_fid.selection_source == SelectionSource.TEMPORARY_FILE_ID
    assert by_fid.relative_path == first_match.relative_path


def test_resolve_current_document_context_and_expiration(tmp_path: Path) -> None:
    sb = build_document_sandbox(tmp_path)
    with pytest.raises(DocumentControlError) as exc_no_ctx:
        sb.service.target_resolver.resolve(operation="metadata", document="current")
    assert exc_no_ctx.value.error_code == "DOCUMENT_CONTEXT_NOT_FOUND"

    # Populate context via basic metadata (no external launch needed)
    sb.service.get_metadata(root="downloads", relative_path="sample_text.pdf")
    cur = sb.service.target_resolver.resolve(operation="metadata", document="current")
    assert cur.selection_source == SelectionSource.CURRENT_DOCUMENT_CONTEXT
    assert cur.relative_path == "sample_text.pdf"

    clear_res = sb.service.clear_context()
    assert clear_res == {"cleared": True, "has_active_context": False}
    with pytest.raises(DocumentControlError) as exc_cleared:
        sb.service.target_resolver.resolve(operation="metadata", document="current")
    assert exc_cleared.value.error_code == "DOCUMENT_CONTEXT_NOT_FOUND"


def test_stale_snapshot_and_external_file_modification_are_detected(tmp_path: Path) -> None:
    sb = build_document_sandbox(tmp_path)
    note = sb.downloads_dir / "notes.txt"
    summary = sb.service._files.find(root="downloads", query="notes.txt")
    assert summary.matches

    # Modify file externally to change size/mtime/identity
    note.write_text("Updated externally to trigger stale snapshot verification!\r\n", encoding="utf-8")
    os.utime(note, (note.stat().st_atime + 5, note.stat().st_mtime + 5))

    with pytest.raises(DocumentControlError) as exc_stale:
        sb.service.target_resolver.resolve(operation="open", index=1, snapshot_id=summary.snapshot_id)
    assert exc_stale.value.error_code in {"DOCUMENT_REFERENCE_STALE", "DOCUMENT_CHANGED_SINCE_READ"}


def test_outside_root_traversal_protected_path_and_unapproved_root_blocked(tmp_path: Path) -> None:
    sb = build_document_sandbox(tmp_path, downloads_approved=False)
    with pytest.raises(DocumentControlError) as exc_unapproved:
        sb.service.target_resolver.resolve(operation="open", root="downloads", relative_path="sample_text.pdf")
    assert exc_unapproved.value.error_code in {"DOCUMENT_ACCESS_DENIED", "DOCUMENT_OPEN_PERMISSION_DENIED"}

    with pytest.raises(DocumentControlError) as exc_unapproved_meta:
        sb.service.target_resolver.resolve(operation="metadata", root="downloads", relative_path="sample_text.pdf")
    assert exc_unapproved_meta.value.error_code == "DOCUMENT_ACCESS_DENIED"

    sb2 = build_document_sandbox(tmp_path / "s2", downloads_approved=True, downloads_open=True)
    outside = tmp_path / "s2" / "outside.pdf"
    outside.write_bytes(b"%PDF-1.4\n%%EOF\n")
    with pytest.raises(DocumentControlError) as exc_escape:
        sb2.service.target_resolver.resolve(operation="open", root="downloads", relative_path="../outside.pdf")
    assert exc_escape.value.error_code in {
        "DOCUMENT_NOT_FOUND",
        "DOCUMENT_TYPE_UNSUPPORTED",
        "PATH_OUTSIDE_APPROVED_ROOT",
    }


def test_dangerous_executable_script_and_credential_files_rejected(tmp_path: Path) -> None:
    sb = build_document_sandbox(tmp_path)
    for bad_name, payload, expected in (
        ("evil.exe", b"MZ\x90\x00", {"DOCUMENT_TYPE_UNSUPPORTED"}),
        ("runner.bat", b"@echo off\r\n", {"DOCUMENT_TYPE_UNSUPPORTED"}),
        ("script.ps1", b"Write-Host 'hi'\r\n", {"DOCUMENT_TYPE_UNSUPPORTED"}),
        ("secrets.txt", b"not for opening\r\n", {"PROTECTED_PATH"}),
        (".env", b"API_KEY=secret\r\n", {"PROTECTED_PATH"}),
        ("private.key", b"PRIVATE KEY", {"PROTECTED_PATH"}),
    ):
        (sb.downloads_dir / bad_name).write_bytes(payload)
        with pytest.raises(DocumentControlError) as exc_bad:
            sb.service.target_resolver.resolve(operation="open", root="downloads", relative_path=bad_name)
        assert exc_bad.value.error_code in expected


def test_source_code_opening_requires_explicit_config_flag(tmp_path: Path) -> None:
    sb_locked = build_document_sandbox(tmp_path / "locked", allow_source_editor_opening=False)
    py_name = sb_locked.fixtures["script_py"].name
    with pytest.raises(DocumentControlError) as exc_locked:
        sb_locked.service.target_resolver.resolve(operation="open", root="downloads", relative_path=py_name)
    assert exc_locked.value.error_code == "DOCUMENT_TYPE_UNSUPPORTED"

    sb_unlocked = build_document_sandbox(tmp_path / "unlocked", allow_source_editor_opening=True)
    target = sb_unlocked.service.target_resolver.resolve(operation="open", root="downloads", relative_path=py_name)
    assert target.relative_path == py_name
