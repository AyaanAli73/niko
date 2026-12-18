"""Tests for create_text, initialize_text, append_text, replace_text, replace_content, preview_edit, and last_edit."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import TextEditOutcome
from tests.fixtures.text.fixture_builder import build_text_sandbox


def test_create_text_exclusive_and_refuses_collision(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    res = sb.service.create_text(root="documents", name="summary.txt", text="Daily summary\r\n")
    assert res.verified is True
    assert res.outcome == TextEditOutcome.TEXT_CREATED_VERIFIED
    assert (sb.documents_dir / "summary.txt").read_bytes() == b"Daily summary\r\n"

    with pytest.raises(TextControlError) as col:
        sb.service.create_text(root="documents", name="summary.txt", text="Overwrite attempt")
    assert col.value.error_code == "DESTINATION_ALREADY_EXISTS"
    assert (sb.documents_dir / "summary.txt").read_bytes() == b"Daily summary\r\n"


def test_initialize_text_only_succeeds_on_zero_byte_file(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    res = sb.service.initialize_text(root="documents", relative_path="empty.txt", text="First contents")
    assert res.verified is True
    assert res.outcome == TextEditOutcome.TEXT_INITIALIZED_VERIFIED
    assert res.backup_created is False
    assert (sb.documents_dir / "empty.txt").read_text(encoding="utf-8") == "First contents"

    with pytest.raises(TextControlError) as nonempty:
        sb.service.initialize_text(root="documents", relative_path="utf8.txt", text="Overwrite attempt")
    assert nonempty.value.error_code == "FILE_NOT_EMPTY"


def test_append_text_preserves_utf16_le_bom_and_crlf(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    res = sb.service.append_text(
        root="documents",
        relative_path="utf16_le.txt",
        text="Appended line",
        append_newline=True,
    )
    assert res.verified is True
    assert res.backup_created is True
    assert res.backup_verified is True
    raw = (sb.documents_dir / "utf16_le.txt").read_bytes()
    assert raw.startswith(b"\xff\xfe")
    decoded = raw[2:].decode("utf-16-le")
    assert "\r\nAppended line" in decoded
    assert "\nAppended line" not in decoded.replace("\r\n", "")


def test_replace_text_ambiguity_specific_index_and_confirmed_all(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    # Ambiguous unspecified
    with pytest.raises(TextControlError) as amb:
        sb.service.replace_text(
            root="documents",
            relative_path="duplicate_matches.txt",
            old_text="Hello",
            new_text="Hi",
            occurrence="unspecified",
        )
    assert amb.value.error_code == "TEXT_MATCH_AMBIGUOUS"

    # Specific index 2
    res_idx = sb.service.replace_text(
        root="documents",
        relative_path="duplicate_matches.txt",
        old_text="Hello",
        new_text="Namaste",
        occurrence="specific_index",
        occurrence_index=2,
    )
    assert res_idx.verified is True
    txt = (sb.documents_dir / "duplicate_matches.txt").read_text(encoding="utf-8")
    assert txt.splitlines() == ["Hello world", "Namaste JARVIS", "Hello again"]

    # Bulk replace all > 1 requires confirmation
    pending = sb.service.replace_text(
        root="documents",
        relative_path="duplicate_matches.txt",
        old_text="Hello",
        new_text="Hey",
        occurrence="all",
    )
    assert pending.status == "NEEDS_CONFIRMATION"
    assert pending.confirmation_reference

    confirmed = sb.service.replace_text(
        root="documents",
        relative_path="duplicate_matches.txt",
        old_text="Hello",
        new_text="Hey",
        occurrence="all",
        confirmation_reference=pending.confirmation_reference,
    )
    assert confirmed.verified is True
    assert (sb.documents_dir / "duplicate_matches.txt").read_text(encoding="utf-8").splitlines() == [
        "Hey world",
        "Namaste JARVIS",
        "Hey again",
    ]


def test_replace_content_requires_confirmation_and_no_change_skips_write(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    pending = sb.service.replace_content(root="documents", relative_path="lf.txt", text="Brand new\n")
    assert pending.status == "NEEDS_CONFIRMATION"
    assert (sb.documents_dir / "lf.txt").read_bytes() == b"Alpha\nBeta\nGamma\n"

    done = sb.service.replace_content(
        root="documents",
        relative_path="lf.txt",
        text="Brand new\n",
        confirmation_reference=pending.confirmation_reference,
    )
    assert done.verified is True
    assert done.backup_verified is True
    assert (sb.documents_dir / "lf.txt").read_bytes() == b"Brand new\n"

    noop = sb.service.replace_content(root="documents", relative_path="lf.txt", text="Brand new\n")
    assert noop.outcome == TextEditOutcome.NO_CONTENT_CHANGE
    assert noop.backup_created is False


def test_preview_edit_has_no_disk_side_effects_and_last_edit_records_receipt(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    before_backups = sb.service.editing_service.backup_manager.inspect_capacity()["count"]
    prev = sb.service.preview_edit(
        operation="append_text",
        root="documents",
        relative_path="utf8.txt",
        text="Preview only",
        append_newline=True,
    )
    assert prev.outcome == TextEditOutcome.DRY_RUN_COMPLETED
    assert prev.backup_created is False
    assert sb.service.editing_service.backup_manager.inspect_capacity()["count"] == before_backups
    assert "Preview only" not in (sb.documents_dir / "utf8.txt").read_text(encoding="utf-8")

    sb.service.append_text(root="documents", relative_path="utf8.txt", text="Real edit", append_newline=True)
    last = sb.service.last_edit()
    assert last["has_last_edit"] is True
    assert last["receipt"]["operation"] == "append_text"
