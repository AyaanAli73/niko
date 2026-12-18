"""Unit tests for reparse-point, symlink, junction, and cloud-placeholder safety guards."""

from __future__ import annotations

import os
from types import SimpleNamespace

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import build_config_from_dict, deep_merge
from jarvis_lite.tools.file_control.reparse_guard import (
    FILE_ATTRIBUTE_OFFLINE,
    FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
    FILE_ATTRIBUTE_RECALL_ON_OPEN,
    FILE_ATTRIBUTE_REPARSE_POINT,
    has_reparse_ancestor,
    inspect_stat_safety,
)
from jarvis_lite.tools.files import FileToolService


def test_inspect_stat_safety_detects_reparse_and_cloud_attributes() -> None:
    rep_stat = SimpleNamespace(
        st_mode=0o040755,
        st_file_attributes=FILE_ATTRIBUTE_REPARSE_POINT,
        st_reparse_tag=0xA0000003,
    )
    rep = inspect_stat_safety(rep_stat)  # type: ignore[arg-type]
    assert rep.is_reparse_point is True
    assert rep.is_reparse_or_symlink is True

    cloud_stat = SimpleNamespace(
        st_mode=0o100644,
        st_file_attributes=FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | FILE_ATTRIBUTE_RECALL_ON_OPEN,
        st_reparse_tag=0x9000101A,
    )
    cloud = inspect_stat_safety(cloud_stat)  # type: ignore[arg-type]
    assert cloud.is_cloud_placeholder is True


def test_scanner_skips_reparse_points_and_cloud_placeholders(tmp_path, monkeypatch) -> None:
    downloads = tmp_path / "Downloads"
    outside = tmp_path / "SecretOutside"
    downloads.mkdir()
    outside.mkdir()
    (downloads / "safe.pdf").write_bytes(b"ok")
    (downloads / "cloud_only.pdf").write_bytes(b"cloud")
    (outside / "secret.pdf").write_bytes(b"nope")

    # Also test real symlink creation if platform permits, plus mocked reparse attribute fallback
    link_dir = downloads / "link_out"
    symlink_created = False
    try:
        os.symlink(outside, link_dir, target_is_directory=True)
        symlink_created = True
    except OSError:
        (downloads / "junction_sim").mkdir()

    orig_inspect = __import__(
        "jarvis_lite.tools.file_control.directory_scanner", fromlist=["inspect_scandir_entry"]
    ).inspect_scandir_entry

    def _mock_inspect(entry):
        rep, st = orig_inspect(entry)
        if entry.name == "cloud_only.pdf" and st is not None:
            from dataclasses import replace

            rep = replace(rep, is_cloud_placeholder=True)
        elif not symlink_created and entry.name == "junction_sim":
            from dataclasses import replace

            rep = replace(rep, is_reparse_point=True)
        return rep, st

    monkeypatch.setattr("jarvis_lite.tools.file_control.directory_scanner.inspect_scandir_entry", _mock_inspect)

    merged = deep_merge(
        DEFAULT_CONFIG_DICT,
        {
            "files": {
                "enabled": True,
                "roots": {"downloads": {"approved": True, "path": str(downloads), "aliases": []}},
            }
        },
    )
    cfg = build_config_from_dict(merged).files
    svc = FileToolService(files_config=cfg, project_root=tmp_path)
    res = svc.find(root="Downloads", extension=".pdf")
    names = [m.name for m in res.matches]
    assert names == ["safe.pdf"]
    assert res.skipped_reparse_points >= 1
    assert res.skipped_cloud_placeholders >= 1


def test_has_reparse_ancestor_catches_intermediate_symlink(tmp_path) -> None:
    root = tmp_path / "Root"
    real_outside = tmp_path / "Outside"
    root.mkdir()
    real_outside.mkdir()
    (real_outside / "nested").mkdir()
    try:
        os.symlink(real_outside, root / "escape", target_is_directory=True)
    except OSError:
        return  # Privileges disabled on non-dev Windows box; junction tested in smoke script
    has_rep, node = has_reparse_ancestor(root / "escape" / "nested", stop_at=root)
    assert has_rep is True
    assert node is not None and node.name == "escape"
