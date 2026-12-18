"""Deterministic offline builder for Phase 04 Part 4.3 plain-text test fixtures."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.config.schema import FilesConfig, TextGuiConfig
from jarvis_lite.tools.file_control.known_folders import KNOWN_FOLDER_GUIDS
from jarvis_lite.tools.text import TextToolService

FIXTURE_NAMES = (
    "utf8",
    "utf8_bom",
    "utf16_le",
    "utf16_be",
    "crlf",
    "lf",
    "mixed_newlines",
    "empty",
    "hindi",
    "emoji",
    "duplicate_matches",
    "invalid_encoding",
    "oversized",
    "binary_disguised_as_text",
    "external_change",
)


def build_text_fixtures(target_dir: Path, *, oversized_bytes: int = 1_100_000) -> dict[str, Path]:
    """Create all 15 deterministic synthetic Part 4.3 fixtures inside `target_dir`."""
    target_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    def _w(key: str, filename: str, data: bytes) -> None:
        p = target_dir / filename
        p.write_bytes(data)
        paths[key] = p

    _w("utf8", "utf8.txt", "Line 1: Alpha\nLine 2: Beta\n".encode("utf-8"))
    _w("utf8_bom", "utf8_bom.txt", "Header with BOM\r\nSecond line\r\n".encode("utf-8-sig"))
    _w("utf16_le", "utf16_le.txt", b"\xff\xfe" + "Hello UTF-16 LE\r\nनमस्ते\r\n".encode("utf-16-le"))
    _w("utf16_be", "utf16_be.txt", b"\xfe\xff" + "Hello UTF-16 BE\nLine 2\n".encode("utf-16-be"))
    _w("crlf", "crlf.txt", b"Alpha\r\nBeta\r\nGamma\r\n")
    _w("lf", "lf.txt", b"Alpha\nBeta\nGamma\n")
    _w("mixed_newlines", "mixed_newlines.txt", b"LineOne\r\nLineTwo\nLineThree\r")
    _w("empty", "empty.txt", b"")
    _w("hindi", "hindi.txt", "नमस्ते दुनिया\r\nमेरा नाम अयान है।\r\n".encode("utf-8"))
    _w("emoji", "emoji.txt", "Check 😀🚀✨\nSurrogate safe 🌍\n".encode("utf-8"))
    _w(
        "duplicate_matches",
        "duplicate_matches.txt",
        "Hello world\r\nHello JARVIS\r\nHello again\r\n".encode("utf-8"),
    )
    _w("invalid_encoding", "invalid_encoding.txt", b"\xff\xfe\x00\xd8bad_utf8_\x80\x81")
    _w("oversized", "oversized.txt", b"A" * oversized_bytes)
    _w("binary_disguised_as_text", "binary_disguised.txt", b"PK\x03\x04\x00\x00\x00binary_payload")
    _w("external_change", "external_change.txt", b"Initial snapshot text\r\n")
    return paths


@dataclass
class TextSandbox:
    root_tmp: Path
    project_root: Path
    documents_dir: Path
    desktop_dir: Path
    downloads_dir: Path
    fixtures: dict[str, Path]
    files_config: FilesConfig
    text_gui_config: TextGuiConfig
    service: TextToolService
    known_folder_resolver: object


def build_text_sandbox(
    tmp_path: Path,
    *,
    documents_approved: bool = True,
    documents_read: bool = True,
    documents_init: bool = True,
    documents_append: bool = True,
    documents_edit: bool = True,
    documents_replace: bool = True,
    documents_create_file: bool = True,
    desktop_approved: bool = False,
    desktop_read: bool = False,
    downloads_approved: bool = False,
    allow_source_file_editing: bool = False,
    populate_fixtures: bool = True,
    max_read_bytes: int = 1_048_576,
    max_edit_bytes: int = 1_048_576,
    max_result_bytes: int = 2_097_152,
    max_payload_bytes: int = 65_536,
    max_backup_count: int = 20,
    max_total_backup_bytes: int = 33_554_432,
    max_single_backup_bytes: int = 1_048_576,
) -> TextSandbox:
    """Build an isolated approved-root sandbox completely separate from real user folders."""
    proj = tmp_path / "proj"
    docs = tmp_path / "home" / "Documents"
    desk = tmp_path / "home" / "Desktop"
    dl = tmp_path / "home" / "Downloads"
    for d in (proj, docs, desk, dl):
        d.mkdir(parents=True, exist_ok=True)

    fixtures = build_text_fixtures(docs) if populate_fixtures else {}

    guid_map = {
        KNOWN_FOLDER_GUIDS["documents"][1].upper(): str(docs),
        KNOWN_FOLDER_GUIDS["desktop"][1].upper(): str(desk),
        KNOWN_FOLDER_GUIDS["downloads"][1].upper(): str(dl),
    }

    def _resolver(guid_str: str) -> str | None:
        return guid_map.get(guid_str.upper())

    raw = get_default_config_dict()
    raw["files"]["enabled"] = True
    raw["files"]["mutations"]["enabled"] = True
    raw["files"]["text"]["enabled"] = True
    raw["files"]["text"]["allow_source_file_editing"] = allow_source_file_editing
    raw["files"]["text"]["max_read_bytes"] = max_read_bytes
    raw["files"]["text"]["max_edit_bytes"] = max_edit_bytes
    raw["files"]["text"]["max_result_bytes"] = max_result_bytes
    raw["files"]["text"]["max_payload_bytes"] = max_payload_bytes
    raw["files"]["text"]["backups"]["max_backup_count"] = max_backup_count
    raw["files"]["text"]["backups"]["max_total_bytes"] = max_total_backup_bytes
    raw["files"]["text"]["backups"]["max_single_backup_bytes"] = max_single_backup_bytes
    raw["text_gui"]["enabled"] = True

    raw["files"]["roots"]["documents"].update(
        {
            "approved": documents_approved,
            "path": str(docs) if documents_approved else "",
            "allow_create_file": documents_create_file,
            "allow_content_read": documents_read,
            "allow_content_initialize": documents_init,
            "allow_content_append": documents_append,
            "allow_content_edit": documents_edit,
            "allow_content_replace": documents_replace,
        }
    )
    raw["files"]["roots"]["desktop"].update(
        {
            "approved": desktop_approved,
            "path": str(desk) if desktop_approved else "",
            "allow_content_read": desktop_read,
        }
    )
    raw["files"]["roots"]["downloads"].update(
        {
            "approved": downloads_approved,
            "path": str(dl) if downloads_approved else "",
        }
    )

    cfg = build_config_from_dict(raw)
    svc = TextToolService(
        files_config=cfg.files,
        text_gui_config=cfg.text_gui,
        project_root=proj,
        known_folder_resolver=_resolver,
        home_dir=tmp_path / "home",
        session_id="test_text",
    )
    return TextSandbox(
        root_tmp=tmp_path,
        project_root=proj,
        documents_dir=docs,
        desktop_dir=desk,
        downloads_dir=dl,
        fixtures=fixtures,
        files_config=cfg.files,
        text_gui_config=cfg.text_gui,
        service=svc,
        known_folder_resolver=_resolver,
    )
