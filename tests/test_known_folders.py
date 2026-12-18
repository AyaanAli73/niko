"""Unit tests for Windows Known Folder discovery vs explicit authorization separation."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.tools.file_control.known_folders import (
    discover_all_known_folders,
    discover_known_folder,
)
from jarvis_lite.tools.file_control.models import RootSource


def test_known_folder_discovery_uses_resolver_and_never_auto_creates(tmp_path) -> None:
    missing_docs = tmp_path / "NonExistentDocs"
    real_down = tmp_path / "MyDownloads"
    real_down.mkdir()

    def _resolver(guid: str) -> str | None:
        if guid.startswith("374DE290"):
            return str(real_down)
        if guid.startswith("FDD39AD0"):
            return str(missing_docs)
        return None

    all_kf = discover_all_known_folders(resolver_fn=_resolver, home_dir=tmp_path)
    assert all_kf["downloads"].source == RootSource.WINDOWS_KNOWN_FOLDER
    assert all_kf["downloads"].exists is True
    assert all_kf["documents"].source == RootSource.WINDOWS_KNOWN_FOLDER
    assert all_kf["documents"].exists is False
    assert not missing_docs.exists()
    assert all_kf["desktop"].source == RootSource.UNVERIFIED_FALLBACK


def test_known_folder_unverified_fallback_redaction(tmp_path) -> None:
    disc = discover_known_folder("desktop", resolver_fn=lambda _: None, home_dir=tmp_path)
    assert disc.source == RootSource.UNVERIFIED_FALLBACK
    redacted = disc.to_dict(include_personal_paths=False)
    assert redacted["resolved_path"] == "<known_folder:desktop>"
    assert Path(str(disc.resolved_path)).name == "Desktop"
