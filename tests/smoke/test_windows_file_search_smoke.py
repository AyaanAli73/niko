"""Controlled Windows filesystem smoke test for Phase 04 Part 4.1 (uses tmp_path isolation)."""

from __future__ import annotations

import platform
import subprocess

import pytest

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import build_config_from_dict, deep_merge
from jarvis_lite.tools.file_control.known_folders import discover_all_known_folders
from jarvis_lite.tools.file_control.models import RootSource
from jarvis_lite.tools.files import FileToolService
from tests.fixtures.files.fixture_builder import build_synthetic_file_workspace


@pytest.mark.smoke
@pytest.mark.skipif(platform.system() != "Windows", reason="Windows Known Folders and junctions are Windows-specific")
def test_windows_known_folder_discovery_and_junction_guard_smoke(tmp_path) -> None:
    # 1. Real SHGetKnownFolderPath discovery read-only check (no scanning of personal files)
    discovered = discover_all_known_folders()
    assert set(discovered.keys()) == {"desktop", "documents", "downloads"}
    assert any(d.source == RootSource.WINDOWS_KNOWN_FOLDER for d in discovered.values())

    # 2. Controlled synthetic Downloads + real NTFS Junction via mklink /J pointing outside root
    ws = build_synthetic_file_workspace(tmp_path)
    junction_path = ws.downloads_dir / "outside_junction"
    proc = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction_path), str(ws.outside_sibling_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    junction_created = proc.returncode == 0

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
    res = svc.find(root="Downloads", extension=".pdf")
    names = {m.name for m in res.matches}
    assert "annual_report.pdf" in names
    assert "outside_secret.pdf" not in names
    if junction_created:
        assert res.skipped_reparse_points >= 1
