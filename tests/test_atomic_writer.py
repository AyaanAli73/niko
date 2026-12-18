"""Fault-injection tests covering every AtomicTextWriter stage (staging, fsync, hash, revalidation, replace, cancel)."""

from __future__ import annotations

import os
import threading

import pytest

from jarvis_lite.tools.file_control.editing.atomic_writer import AtomicTextWriter
from jarvis_lite.tools.file_control.editing.edit_planner import plan_text_edit
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import TextOperation
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.reparse_guard import FILE_ATTRIBUTE_READONLY
from tests.fixtures.text.fixture_builder import build_text_sandbox


def _make_append_plan(sb, rel: str = "utf8.txt", txt: str = "extra"):
    return plan_text_edit(
        request_id="req1",
        operation=TextOperation.APPEND_TEXT,
        root_name="documents",
        relative_path=rel,
        files_config=sb.files_config,
        root_registry=sb.service.editing_service._root_registry,
        project_root=sb.project_root,
        text=txt,
    )


def _temp_files_in_docs(sb) -> list[str]:
    return [p.name for p in sb.documents_dir.iterdir() if ".jarvis_tmp_" in p.name]


def test_atomic_writer_failures_preserve_original_and_clean_temp(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    orig = (sb.documents_dir / "utf8.txt").read_bytes()

    # 1. Stage interrupted mid-write / size mismatch
    plan = _make_append_plan(sb)
    writer_bad_hash = AtomicTextWriter()
    writer_bad_hash._verify_staged_hook = None  # ensure normal stage, test post-write verify failure cleanly
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            "jarvis_lite.tools.file_control.editing.atomic_writer.verify_staged_file",
            lambda **kw: (_ for _ in ()).throw(TextControlError("STAGED_CONTENT_VERIFICATION_FAILED", "Corrupt stage")),
        )
        with pytest.raises(TextControlError) as exc:
            writer_bad_hash.execute_commit(plan=plan, max_edit_bytes=1_048_576, deadline_monotonic=9e18)
        assert exc.value.error_code == "STAGED_CONTENT_VERIFICATION_FAILED"
    assert (sb.documents_dir / "utf8.txt").read_bytes() == orig
    assert _temp_files_in_docs(sb) == []

    # 2. Pre-commit external modification conflict
    plan2 = _make_append_plan(sb)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            "jarvis_lite.tools.file_control.editing.atomic_writer.revalidate_expected_version",
            lambda **kw: (_ for _ in ()).throw(TextControlError("TEXT_CONTENT_CONFLICT", "External edit")),
        )
        with pytest.raises(TextControlError) as exc2:
            AtomicTextWriter().execute_commit(plan=plan2, max_edit_bytes=1_048_576, deadline_monotonic=9e18)
        assert exc2.value.error_code == "TEXT_CONTENT_CONFLICT"
    assert (sb.documents_dir / "utf8.txt").read_bytes() == orig
    assert _temp_files_in_docs(sb) == []

    # 3. Replacement OS/Win32 failure preserves original & removes temp
    plan3 = _make_append_plan(sb)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            "jarvis_lite.tools.file_control.editing.atomic_writer.publish_staged_file",
            lambda **kw: (_ for _ in ()).throw(FileMutationError("FILE_SHARING_VIOLATION", "Locked by editor")),
        )
        with pytest.raises(TextControlError) as exc3:
            AtomicTextWriter().execute_commit(plan=plan3, max_edit_bytes=1_048_576, deadline_monotonic=9e18)
        assert exc3.value.error_code == "FILE_SHARING_VIOLATION"
    assert (sb.documents_dir / "utf8.txt").read_bytes() == orig
    assert _temp_files_in_docs(sb) == []


def test_cancellation_before_staging_and_after_commit(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    orig = (sb.documents_dir / "utf8.txt").read_bytes()

    plan1 = _make_append_plan(sb, txt="cancel_early")
    tok1 = threading.Event()
    tok1.set()
    with pytest.raises(TextControlError) as c1:
        AtomicTextWriter().execute_commit(plan=plan1, max_edit_bytes=1_048_576, deadline_monotonic=9e18, cancel_token=tok1)
    assert c1.value.error_code == "CANCELLED"
    assert (sb.documents_dir / "utf8.txt").read_bytes() == orig

    # Cancel triggered right as commit completes is reported honestly via cancelled_after_commit=True
    plan2 = _make_append_plan(sb, txt="committed_then_cancelled")
    tok2 = threading.Event()
    orig_pub = __import__("jarvis_lite.tools.file_control.editing.atomic_writer", fromlist=["publish_staged_file"]).publish_staged_file

    def _pub_then_cancel(**kw):
        orig_pub(**kw)
        tok2.set()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("jarvis_lite.tools.file_control.editing.atomic_writer.publish_staged_file", _pub_then_cancel)
        out = AtomicTextWriter().execute_commit(plan=plan2, max_edit_bytes=1_048_576, deadline_monotonic=9e18, cancel_token=tok2)
        assert out.committed is True
        assert out.cancelled_after_commit is True


def test_blocks_hard_linked_and_readonly_files(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    p = sb.documents_dir / "hardlink.txt"
    p.write_text("alpha", encoding="utf-8")
    p2 = sb.documents_dir / "hardlink_alias.txt"
    os.link(p, p2)

    with pytest.raises(TextControlError) as hl:
        sb.service.append_text(root="documents", relative_path="hardlink.txt", text="more")
    assert hl.value.error_code == "TEXT_METADATA_UNSUPPORTED"

    ro = sb.documents_dir / "readonly.txt"
    ro.write_text("locked", encoding="utf-8")
    import ctypes

    ctypes.windll.kernel32.SetFileAttributesW(str(ro), FILE_ATTRIBUTE_READONLY)
    try:
        with pytest.raises(TextControlError) as ro_exc:
            sb.service.append_text(root="documents", relative_path="readonly.txt", text="more")
        assert ro_exc.value.error_code == "TEXT_METADATA_UNSUPPORTED"
    finally:
        ctypes.windll.kernel32.SetFileAttributesW(str(ro), 0x80)
