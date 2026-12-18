"""Controlled temporary filesystem fixtures for Phase 04 Part 4.2 mutation testing."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import build_config_from_dict, deep_merge
from jarvis_lite.config.schema import FilesConfig


@dataclass(frozen=True)
class MutationFixtureWorkspace:
    """Isolated writable + read-only + outside-root directory fixture."""

    base_dir: Path
    home_dir: Path
    desktop_dir: Path
    documents_dir: Path
    downloads_dir: Path
    outside_dir: Path

    def known_folder_resolver(self, guid_or_id: str) -> str | None:
        g = guid_or_id.upper()
        if g in {"B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "DESKTOP"}:
            return str(self.desktop_dir)
        if g in {"FDD39AD0-238F-46AF-ADB4-6C85480369C7", "DOCUMENTS"}:
            return str(self.documents_dir)
        if g in {"374DE290-123F-4565-9164-39C4925E467B", "DOWNLOADS"}:
            return str(self.downloads_dir)
        return None


def build_mutation_fixture(tmp_path: Path) -> MutationFixtureWorkspace:
    """Construct controlled fixture directories and harmless synthetic files."""
    home = tmp_path / "mutation_user"
    desktop = home / "Desktop"
    documents = home / "Documents"
    downloads = home / "Downloads"
    outside = home / "outside_approved_root"

    for d in (desktop, documents, downloads, outside):
        d.mkdir(parents=True, exist_ok=True)

    now = time.time()

    def _write(p: Path, content: bytes, age: float = 120.0) -> Path:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        os.utime(p, (now - age, now - age))
        return p

    # Desktop (writable for tests unless overridden)
    (desktop / "Empty Project").mkdir(exist_ok=True)
    _write(desktop / "Old Project" / "readme.md", b"# Old Project\n", 300)
    (desktop / "Existing Project").mkdir(exist_ok=True)
    _write(desktop / "existing.txt", b"EXISTING_CONTENT_DO_NOT_OVERWRITE", 600)
    _write(desktop / "rename_me.txt", b"RENAME_PAYLOAD_BYTES_123", 100)
    _write(desktop / "Hindi Notes.txt", b"HINDI_BYTES", 200)

    # Documents (writable)
    _write(documents / "report.txt", b"ORIGINAL_REPORT_BYTES", 250)
    _write(documents / "project.txt", b"EXISTING_PROJECT_BYTES_KEEP_INTACT", 500)

    # Downloads (typically kept read-only in permission-separation tests)
    _write(downloads / "protected_by_policy.txt", b"READ_ONLY_ROOT_FILE", 400)
    _write(downloads / "alpha.txt", b"ALPHA", 50)
    _write(downloads / "beta.txt", b"BETA", 40)

    # Outside approved root
    _write(outside / "must_not_change.txt", b"OUTSIDE_UNTOUCHED", 100)

    return MutationFixtureWorkspace(
        base_dir=tmp_path,
        home_dir=home,
        desktop_dir=desktop,
        documents_dir=documents,
        downloads_dir=downloads,
        outside_dir=outside,
    )


def build_test_files_config(
    *,
    desktop_write: bool = True,
    documents_write: bool = True,
    downloads_write: bool = False,
    downloads_approved: bool = True,
    allow_source: bool = False,
    allow_ext_change: bool = False,
    allow_case_only: bool = False,
    mutations_enabled: bool = True,
) -> FilesConfig:
    """Build an in-memory FilesConfig isolating read vs granular write grants."""
    merged = deep_merge(
        DEFAULT_CONFIG_DICT,
        {
            "files": {
                "enabled": True,
                "roots": {
                    "desktop": {
                        "approved": True,
                        "path": "",
                        "aliases": [],
                        "allow_create_folder": desktop_write,
                        "allow_create_file": desktop_write,
                        "allow_rename_file": desktop_write,
                        "allow_rename_folder": desktop_write,
                    },
                    "documents": {
                        "approved": True,
                        "path": "",
                        "aliases": [],
                        "allow_create_folder": documents_write,
                        "allow_create_file": documents_write,
                        "allow_rename_file": documents_write,
                        "allow_rename_folder": documents_write,
                    },
                    "downloads": {
                        "approved": downloads_approved,
                        "path": "",
                        "aliases": [],
                        "allow_create_folder": downloads_write,
                        "allow_create_file": downloads_write,
                        "allow_rename_file": downloads_write,
                        "allow_rename_folder": downloads_write,
                    },
                },
                "mutations": {
                    "enabled": mutations_enabled,
                    "allow_source_file_creation": allow_source,
                    "allow_extension_changes": allow_ext_change,
                    "allow_case_only_rename": allow_case_only,
                },
            }
        },
    )
    return build_config_from_dict(merged).files
