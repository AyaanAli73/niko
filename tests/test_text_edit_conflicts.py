"""Tests for content-version conflict detection, snapshot invalidation, and no silent auto-merge/retry."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from tests.fixtures.text.fixture_builder import build_text_sandbox


def test_external_same_size_modification_triggers_conflict(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    r1 = sb.service.read_text(root="documents", relative_path="external_change.txt")
    orig_bytes = (sb.documents_dir / "external_change.txt").read_bytes()

    # Same byte length external overwrite
    mutated = orig_bytes.replace(b"Initial", b"Changed")
    assert len(mutated) == len(orig_bytes)
    (sb.documents_dir / "external_change.txt").write_bytes(mutated)

    with pytest.raises(TextControlError) as conf:
        sb.service.append_text(
            root="documents",
            relative_path="external_change.txt",
            text="Append after external change",
            expected_version_id=r1.version.version_id,
        )
    assert conf.value.error_code in {"TEXT_CONTENT_VERSION_STALE", "TEXT_CONTENT_CONFLICT"}
    assert (sb.documents_dir / "external_change.txt").read_bytes() == mutated


def test_external_replacement_mid_commit_raises_conflict_and_preserves_disk(tmp_path, monkeypatch) -> None:
    sb = build_text_sandbox(tmp_path)
    from jarvis_lite.tools.file_control.editing.atomic_writer import AtomicTextWriter

    orig_stage = AtomicTextWriter.execute_commit
    target_path = sb.documents_dir / "utf8.txt"

    def _tamper_during_commit(self_w, **kwargs):
        # Externally recreate target file right before commit
        target_path.unlink()
        target_path.write_bytes(b"Externally recreated!\n")
        return orig_stage(self_w, **kwargs)

    monkeypatch.setattr(AtomicTextWriter, "execute_commit", _tamper_during_commit)
    with pytest.raises(TextControlError) as exc:
        sb.service.append_text(root="documents", relative_path="utf8.txt", text="Jarvis edit")
    assert exc.value.error_code == "TEXT_CONTENT_CONFLICT"
    assert target_path.read_bytes() == b"Externally recreated!\n"


def test_snapshot_invalidated_and_confirmation_rechecks_content_hash(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    pending = sb.service.replace_content(root="documents", relative_path="lf.txt", text="Replaced cleanly\n")
    assert pending.status == "NEEDS_CONFIRMATION"

    # Modify file externally before confirmation is submitted
    (sb.documents_dir / "lf.txt").write_bytes(b"External edit happened meanwhile\n")
    with pytest.raises(TextControlError) as conf_exc:
        sb.service.replace_content(
            root="documents",
            relative_path="lf.txt",
            text="Replaced cleanly\n",
            confirmation_reference=pending.confirmation_reference,
        )
    assert conf_exc.value.error_code in {"PERMISSION_DENIED", "CONFIRMATION_INVALID", "TARGET_CHANGED", "TEXT_CONTENT_CONFLICT"}
    assert (sb.documents_dir / "lf.txt").read_bytes() == b"External edit happened meanwhile\n"
