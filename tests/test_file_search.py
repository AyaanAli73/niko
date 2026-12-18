"""Tests for bounded scanning, depth/entry limits, timeouts, cancellation, Unicode & facade."""

from __future__ import annotations

import threading

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import build_config_from_dict, deep_merge
from jarvis_lite.tools.file_control.models import TerminationReason
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.fixture_builder import build_synthetic_file_workspace


def _make_service(tmp_path, extra_files_cfg=None) -> FileToolService:
    ws = build_synthetic_file_workspace(tmp_path)
    base_files = {
        "enabled": True,
        "roots": {
            "desktop": {"approved": True, "path": "", "aliases": []},
            "documents": {"approved": True, "path": "", "aliases": []},
            "downloads": {"approved": True, "path": "", "aliases": []},
        },
    }
    if extra_files_cfg:
        base_files.update(extra_files_cfg)
    merged = deep_merge(DEFAULT_CONFIG_DICT, {"files": base_files})
    cfg = build_config_from_dict(merged).files
    return FileToolService(
        files_config=cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
        session_id="test-session",
    )


def test_find_pdf_in_downloads_and_excludes_protected_and_sibling(tmp_path) -> None:
    svc = _make_service(tmp_path)
    res = svc.find(root="Downloads", extension=".pdf")
    assert res.status == "VERIFIED"
    names = {m.name for m in res.matches}
    assert "annual_report.pdf" in names
    assert "invoice_march.pdf" in names
    assert "रिपोर्ट_2026.pdf" in names
    assert "old_invoice.pdf" in names
    assert "outside_secret.pdf" not in names
    assert "id_rsa_secret.txt" not in names
    assert res.skipped_protected_dirs >= 2


def test_depth_limit_and_entry_limit_partial_reporting(tmp_path) -> None:
    svc = _make_service(tmp_path, {"default_max_depth": 2})
    deep_res = svc.find(root="Documents", extension=".pdf")
    names = {m.name for m in deep_res.matches}
    assert "deep_doc_2.pdf" in names
    assert "deep_doc_5.pdf" not in names
    assert deep_res.termination_reason == TerminationReason.DEPTH_LIMIT_REACHED
    assert deep_res.partial is True

    svc_cap = _make_service(tmp_path, {"max_scanned_directories": 10})
    # Test small entry limit
    res_small_limit = svc_cap.find(root="Downloads", limit=2)
    assert res_small_limit.returned_count == 2
    assert res_small_limit.total_candidates_matched > 2
    assert res_small_limit.termination_reason == TerminationReason.LIMIT_REACHED
    assert res_small_limit.partial is True


def test_unicode_hindi_filename_search_and_cancellation(tmp_path) -> None:
    svc = _make_service(tmp_path)
    hi = svc.find(root="Downloads", query="रिपोर्ट")
    assert hi.status == "VERIFIED"
    assert [m.name for m in hi.matches] == ["रिपोर्ट_2026.pdf"]

    ev = threading.Event()
    ev.set()
    cancelled = svc.find(root="Downloads", cancel_token=ev)
    assert cancelled.status == "CANCELLED"
    assert cancelled.termination_reason == TerminationReason.CANCELLED
    assert cancelled.error_code == "SEARCH_CANCELLED"
    assert cancelled.returned_count == 0


def test_list_directory_depth_zero_and_dry_run(tmp_path) -> None:
    svc = _make_service(tmp_path)
    top_only = svc.list_directory(root="Desktop")
    names = {m.name for m in top_only.matches}
    assert "automation_script.py" in names
    assert "Projects" in names
    assert "helper.py" not in names

    dry = svc.find(root="Downloads", extension=".pdf", dry_run=True)
    assert dry.status == "DRY_RUN"
    assert dry.returned_count == 0
    assert dry.scanned_entries == 0
