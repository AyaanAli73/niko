"""Offline synthetic filesystem fixtures for Phase 04 Part 4.1 testing."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FileTestWorkspace:
    """Isolated temporary directory layout simulating Windows Desktop/Documents/Downloads + outside sibling."""

    base_dir: Path
    home_dir: Path
    desktop_dir: Path
    documents_dir: Path
    downloads_dir: Path
    outside_sibling_dir: Path

    def known_folder_resolver(self, guid_or_id: str) -> str | None:
        g = guid_or_id.upper()
        if g in {"B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "DESKTOP"}:
            return str(self.desktop_dir)
        if g in {"FDD39AD0-238F-46AF-ADB4-6C85480369C7", "DOCUMENTS"}:
            return str(self.documents_dir)
        if g in {"374DE290-123F-4565-9164-39C4925E467B", "DOWNLOADS"}:
            return str(self.downloads_dir)
        return None


def build_synthetic_file_workspace(tmp_path: Path) -> FileTestWorkspace:
    """Create a deterministic, isolated synthetic folder hierarchy for unit and smoke tests."""
    home = tmp_path / "synthetic_user"
    desktop = home / "Desktop"
    documents = home / "Documents"
    downloads = home / "Downloads"
    outside = home / "Downloads_Outside"

    for d in (desktop, documents, downloads, outside):
        d.mkdir(parents=True, exist_ok=True)

    now = time.time()

    def _touch(path: Path, size_bytes: int, age_seconds: float) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"X" * size_bytes)
        ts = now - age_seconds
        os.utime(path, (ts, ts))
        return path

    # Downloads root
    _touch(downloads / "annual_report.pdf", 2048, 3600)
    _touch(downloads / "invoice_march.pdf", 5120, 120)
    _touch(downloads / "resume_final.pdf", 1024, 86400 * 3)
    _touch(downloads / "notes.txt", 256, 86400 * 10)
    _touch(downloads / "रिपोर्ट_2026.pdf", 3072, 600)
    _touch(downloads / "archive" / "old_invoice.pdf", 4096, 86400 * 40)
    # Protected segment inside downloads (must be skipped automatically!)
    _touch(downloads / ".ssh" / "id_rsa_secret.txt", 128, 60)
    _touch(downloads / ".git" / "config", 128, 60)

    # Desktop root
    _touch(desktop / "automation_script.py", 1500, 1800)
    _touch(desktop / "wallpaper.png", 12000, 7200)
    _touch(desktop / "Projects" / "helper.py", 900, 300)
    (desktop / "EmptyFolder").mkdir(exist_ok=True)

    # Documents root (including deep nesting depth 0..6)
    _touch(documents / "Do not delete.txt", 500, 900)
    _touch(documents / "meeting_notes.md", 800, 200)
    deep = documents
    for lvl in range(1, 7):
        deep = deep / f"lvl_{lvl}"
        deep.mkdir(exist_ok=True)
        _touch(deep / f"deep_doc_{lvl}.pdf", 100 * lvl, 3000 + lvl)

    # Outside sibling directory (must NEVER appear in Downloads search!)
    _touch(outside / "outside_secret.pdf", 4096, 30)

    return FileTestWorkspace(
        base_dir=tmp_path,
        home_dir=home,
        desktop_dir=desktop,
        documents_dir=documents,
        downloads_dir=downloads,
        outside_sibling_dir=outside,
    )
