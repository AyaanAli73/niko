"""Unit tests for file_type groups, size decimal/binary units, date windows, and sorting."""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta

import pytest

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import build_config_from_dict, deep_merge
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.search_filters import (
    parse_human_size_bytes,
    resolve_modified_window,
)
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.fixture_builder import build_synthetic_file_workspace


def test_parse_human_size_decimal_vs_binary() -> None:
    assert parse_human_size_bytes("10 MB") == 10_000_000
    assert parse_human_size_bytes("10 MiB") == 10 * 1024 * 1024
    assert parse_human_size_bytes("2 KB") == 2000
    assert parse_human_size_bytes("2 KiB") == 2048
    with pytest.raises(FileControlError):
        parse_human_size_bytes("-5 MB")


def test_date_window_local_timezone() -> None:
    now_local = datetime(2026, 6, 15, 14, 30, 0).astimezone()
    start_ts, end_ts = resolve_modified_window("today", now_local=now_local)
    assert start_ts <= now_local.timestamp()
    assert end_ts is None

    y_start, y_end = resolve_modified_window("yesterday", now_local=now_local)
    assert y_end is not None and y_start < y_end < start_ts

    d_start, _ = resolve_modified_window("last 7 days", now_local=now_local)
    assert abs(d_start - (now_local - timedelta(days=7)).timestamp()) < 1.0


def test_file_type_size_date_and_sorting_integration(tmp_path) -> None:
    ws = build_synthetic_file_workspace(tmp_path)
    merged = deep_merge(
        DEFAULT_CONFIG_DICT,
        {
            "files": {
                "enabled": True,
                "roots": {
                    "desktop": {"approved": True, "path": "", "aliases": []},
                    "downloads": {"approved": True, "path": "", "aliases": []},
                },
            }
        },
    )
    svc = FileToolService(
        files_config=build_config_from_dict(merged).files,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )

    py_res = svc.find(root="Desktop", file_type="python")
    assert {m.name for m in py_res.matches} == {"automation_script.py", "helper.py"}

    large = svc.find(root="Downloads", min_size_bytes=3000, sort_by="size_desc")
    assert [m.name for m in large.matches] == ["invoice_march.pdf", "old_invoice.pdf", "रिपोर्ट_2026.pdf"]

    latest = svc.find_latest(root="Downloads", extension=".pdf", limit=2)
    assert [m.name for m in latest.matches] == ["invoice_march.pdf", "रिपोर्ट_2026.pdf"]

    # Touch a brand new file and re-run today window
    new_f = ws.downloads_dir / "today_new.txt"
    new_f.write_bytes(b"abc")
    os.utime(new_f, (time.time(), time.time()))
    today_res = svc.find(root="Downloads", modified_window="today", extension=".txt")
    assert [m.name for m in today_res.matches] == ["today_new.txt"]


def test_conflicting_filters_rejected(tmp_path) -> None:
    ws = build_synthetic_file_workspace(tmp_path)
    merged = deep_merge(
        DEFAULT_CONFIG_DICT,
        {
            "files": {
                "enabled": True,
                "roots": {"downloads": {"approved": True, "path": "", "aliases": []}},
            }
        },
    )
    svc = FileToolService(
        files_config=build_config_from_dict(merged).files,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )
    with pytest.raises(FileControlError) as ei1:
        svc.find(root="Downloads", min_size_bytes=5000, max_size_bytes=100)
    assert ei1.value.error_code == "INVALID_SEARCH_FILTER"

    with pytest.raises(FileControlError) as ei2:
        svc.find(root="Downloads", entry_type="directory", extension=".pdf")
    assert ei2.value.error_code == "INVALID_SEARCH_FILTER"
