"""Tests for bounded safe plain-text reading, permissions, extension allowlist, and symlink/secret guards."""

from __future__ import annotations

import os

import pytest

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from tests.fixtures.text.fixture_builder import build_text_sandbox


def test_read_approved_utf8_hindi_and_utf16_files(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    r_hi = sb.service.read_text(root="documents", relative_path="hindi.txt")
    assert "नमस्ते दुनिया" in r_hi.content
    assert r_hi.encoding == "utf-8"
    assert r_hi.version.version_id

    r_le = sb.service.read_text(root="documents", relative_path="utf16_le.txt")
    assert r_le.encoding == "utf-16-le"
    assert r_le.bom_present is True


def test_read_bounded_character_preview_and_oversized_rejection(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path, max_read_bytes=1024)
    small_preview = sb.service.read_text(root="documents", relative_path="hindi.txt", max_characters=5)
    assert small_preview.truncated is True
    assert len(small_preview.content) == 5

    with pytest.raises(TextControlError) as exc:
        sb.service.read_text(root="documents", relative_path="oversized.txt")
    assert exc.value.error_code == "TEXT_FILE_TOO_LARGE"


def test_read_permission_denied_when_root_unapproved_or_read_flag_false(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path, documents_approved=True, documents_read=False)
    with pytest.raises(TextControlError) as exc:
        sb.service.read_text(root="documents", relative_path="utf8.txt")
    assert exc.value.error_code == "TEXT_READ_PERMISSION_DENIED"


def test_read_blocks_binary_source_when_disabled_secrets_and_symlinks(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path, allow_source_file_editing=False)

    with pytest.raises(TextControlError) as bin_exc:
        sb.service.read_text(root="documents", relative_path="binary_disguised.txt")
    assert bin_exc.value.error_code == "TEXT_FILE_UNSUPPORTED"

    (sb.documents_dir / "app.py").write_text("print('hi')\n", encoding="utf-8")
    with pytest.raises(TextControlError) as py_exc:
        sb.service.read_text(root="documents", relative_path="app.py")
    assert py_exc.value.error_code == "TEXT_FILE_UNSUPPORTED"

    (sb.documents_dir / ".env").write_text("SECRET=1\n", encoding="utf-8")
    with pytest.raises(TextControlError) as env_exc:
        sb.service.read_text(root="documents", relative_path=".env")
    assert env_exc.value.error_code == "PROTECTED_PATH"

    outside = tmp_path / "secret.txt"
    outside.write_text("outside", encoding="utf-8")
    link = sb.documents_dir / "link.txt"
    try:
        os.symlink(outside, link)
    except OSError:
        pytest.skip("Symlink privilege not enabled on test user")
    with pytest.raises(TextControlError) as sym_exc:
        sb.service.read_text(root="documents", relative_path="link.txt")
    assert sym_exc.value.error_code == "REPARSE_POINT_REJECTED"


def test_read_blocks_reparse_attribute_unconditionally(tmp_path, monkeypatch) -> None:
    sb = build_text_sandbox(tmp_path)
    from jarvis_lite.tools.file_control.reparse_guard import EntrySafetyReport

    monkeypatch.setattr(
        "jarvis_lite.tools.file_control.editing.eligibility.inspect_stat_safety",
        lambda st, exists=True: EntrySafetyReport(
            exists=True,
            is_symlink=False,
            is_reparse_point=True,
            is_cloud_placeholder=False,
            is_system=False,
            is_hidden=False,
            is_read_only=False,
            error="Mocked reparse point",
        ),
    )
    with pytest.raises(TextControlError) as exc:
        sb.service.read_text(root="documents", relative_path="utf8.txt")
    assert exc.value.error_code == "REPARSE_POINT_REJECTED"
