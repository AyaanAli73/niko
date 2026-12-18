"""Unit tests for file metadata inspection (never reading file contents)."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import build_config_from_dict, deep_merge
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.fixture_builder import build_synthetic_file_workspace


def test_metadata_inspection_does_not_open_file_contents(tmp_path, monkeypatch) -> None:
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
    )

    real_open = Path.open

    def _forbid_open(self, *args, **kwargs):
        raise AssertionError(f"Metadata inspection must NEVER open file contents: {self}")

    monkeypatch.setattr(Path, "open", _forbid_open)
    try:
        search = svc.find(root="Downloads", query="annual_report.pdf")
        assert search.returned_count == 1
        meta = svc.get_metadata(index=1)
        assert meta.name == "annual_report.pdf"
        assert meta.size_bytes == 2048
        assert meta.extension == ".pdf"
        assert meta.modified_at_utc is not None
        assert meta.created_at_utc is not None

        meta_path = svc.get_metadata(root="Downloads", path="notes.txt")
        assert meta_path.size_bytes == 256
    finally:
        monkeypatch.setattr(Path, "open", real_open)
