"""Tests for backup verification, storage bounds, no auto-pruning, and backup failure blocking."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from tests.fixtures.text.fixture_builder import build_text_sandbox


def test_backup_stores_exact_original_bytes_outside_search_roots(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    orig_bytes = (sb.documents_dir / "utf8_bom.txt").read_bytes()

    res = sb.service.append_text(root="documents", relative_path="utf8_bom.txt", text="After BOM", append_newline=True)
    assert res.backup_created is True
    assert res.backup_verified is True
    bref = res.backup_reference
    assert bref is not None

    backup_abs = sb.project_root / bref["backup_relative_path"]
    assert backup_abs.is_file()
    assert backup_abs.read_bytes() == orig_bytes
    assert not str(backup_abs).startswith(str(sb.documents_dir))


def test_backup_limits_refuse_edits_without_auto_pruning(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path, max_backup_count=2)
    sb.service.append_text(root="documents", relative_path="utf8.txt", text="1")
    sb.service.append_text(root="documents", relative_path="utf8.txt", text="2")
    before = (sb.documents_dir / "utf8.txt").read_bytes()

    with pytest.raises(TextControlError) as lim:
        sb.service.append_text(root="documents", relative_path="utf8.txt", text="3")
    assert lim.value.error_code == "BACKUP_STORAGE_LIMIT_REACHED"
    assert sb.service.editing_service.backup_manager.inspect_capacity()["count"] == 2
    assert (sb.documents_dir / "utf8.txt").read_bytes() == before


def test_failed_backup_verification_blocks_target_edit(tmp_path, monkeypatch) -> None:
    sb = build_text_sandbox(tmp_path)
    before = (sb.documents_dir / "utf8.txt").read_bytes()

    monkeypatch.setattr(
        sb.service.editing_service.backup_manager,
        "create_verified_backup",
        lambda **kw: (_ for _ in ()).throw(TextControlError("BACKUP_VERIFICATION_FAILED", "Hash mismatch on backup")),
    )
    with pytest.raises(TextControlError) as bfail:
        sb.service.append_text(root="documents", relative_path="utf8.txt", text="Should not write")
    assert bfail.value.error_code == "BACKUP_VERIFICATION_FAILED"
    assert (sb.documents_dir / "utf8.txt").read_bytes() == before
