"""Tests for session-bound FileSearchSnapshot expiry, stale detection, and context clearing."""

from __future__ import annotations

import pytest

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import build_config_from_dict, deep_merge
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.fixture_builder import build_synthetic_file_workspace


def test_snapshot_stale_detection_and_clear_and_session_switch(tmp_path) -> None:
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
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
        session_id="sess-1",
    )

    res = svc.find(root="Downloads", query="notes.txt")
    assert res.returned_count == 1
    assert res.snapshot_id is not None

    # Mutate file on disk after snapshot -> must raise FILE_REFERENCE_STALE
    (ws.downloads_dir / "notes.txt").write_bytes(b"changed size content")
    with pytest.raises(FileControlError) as ei_stale:
        svc.get_metadata(index=1)
    assert ei_stale.value.error_code == "FILE_REFERENCE_STALE"

    # Switching session clears previous snapshot
    svc.set_session_id("sess-2")
    with pytest.raises(FileControlError) as ei_exp:
        svc.get_metadata(index=1)
    assert ei_exp.value.error_code == "SEARCH_SNAPSHOT_EXPIRED"

    # Re-search then explicit clear
    svc.find(root="Downloads", extension=".pdf")
    assert svc.search_status()["snapshot"]["active_snapshots"] == 1
    svc.clear_search_context()
    assert svc.search_status()["snapshot"]["active_snapshots"] == 0
