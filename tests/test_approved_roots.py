"""Tests for ApprovedRootRegistry fail-closed behavior and root governance."""

from __future__ import annotations

import pytest

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import build_config_from_dict, deep_merge
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import RootApprovalState
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from tests.fixtures.files.fixture_builder import build_synthetic_file_workspace


def test_default_roots_unapproved_even_when_discovered(tmp_path) -> None:
    ws = build_synthetic_file_workspace(tmp_path)
    merged = deep_merge(DEFAULT_CONFIG_DICT, {"files": {"enabled": True}})
    cfg = build_config_from_dict(merged).files
    reg = ApprovedRootRegistry(
        cfg,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )
    roots = {r.root_id: r for r in reg.list_roots()}
    assert roots["desktop"].exists is True
    assert roots["desktop"].approval_state == RootApprovalState.UNAPPROVED
    assert roots["desktop"].is_searchable is False

    with pytest.raises(FileControlError) as ei:
        reg.resolve_requested_roots("Downloads")
    assert ei.value.error_code == "ROOT_NOT_APPROVED"

    with pytest.raises(FileControlError) as ei_all:
        reg.resolve_requested_roots(None)
    assert ei_all.value.error_code == "ROOT_APPROVAL_REQUIRED"


def test_unknown_root_and_disabled_feature_rejected(tmp_path) -> None:
    ws = build_synthetic_file_workspace(tmp_path)
    cfg_disabled = build_config_from_dict(DEFAULT_CONFIG_DICT).files
    reg_dis = ApprovedRootRegistry(
        cfg_disabled,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )
    with pytest.raises(FileControlError) as ei:
        reg_dis.resolve_requested_roots("Downloads")
    assert ei.value.error_code == "FILES_FEATURE_DISABLED"

    merged = deep_merge(
        DEFAULT_CONFIG_DICT,
        {
            "files": {
                "enabled": True,
                "roots": {"downloads": {"approved": True, "path": "", "aliases": []}},
            }
        },
    )
    reg_ok = ApprovedRootRegistry(
        build_config_from_dict(merged).files,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )
    with pytest.raises(FileControlError) as ei_nf:
        reg_ok.resolve_requested_roots("System32")
    assert ei_nf.value.error_code == "ROOT_NOT_FOUND"

    resolved = reg_ok.resolve_requested_roots("downloads")
    assert len(resolved) == 1 and resolved[0].root_id == "downloads"


def test_custom_protected_or_unc_root_marked_unsafe(tmp_path) -> None:
    merged = deep_merge(
        DEFAULT_CONFIG_DICT,
        {
            "files": {
                "enabled": True,
                "roots": {
                    "desktop": {"approved": True, "path": r"C:\Windows", "aliases": []},
                    "documents": {"approved": True, "path": r"\\server\share", "aliases": []},
                    "downloads": {"approved": True, "path": str(tmp_path / "MissingFolder"), "aliases": []},
                },
            }
        },
    )
    cfg = build_config_from_dict(merged).files
    reg = ApprovedRootRegistry(cfg, project_root=tmp_path)
    roots = {r.root_id: r for r in reg.list_roots()}
    assert roots["desktop"].approval_state == RootApprovalState.INVALID_OR_UNSAFE
    assert roots["documents"].approval_state == RootApprovalState.INVALID_OR_UNSAFE
    assert roots["downloads"].approval_state == RootApprovalState.MISSING_ON_DISK
