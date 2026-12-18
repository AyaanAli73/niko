"""Extension normalization and deterministic trusted file-type groups (filename metadata only)."""

from __future__ import annotations

import re

from jarvis_lite.tools.file_control.errors import FileControlError

_VALID_EXT_RE = re.compile(r"^\.[a-z0-9][a-z0-9._+-]{0,23}$", re.IGNORECASE)

FILE_TYPE_GROUPS: dict[str, frozenset[str]] = {
    "pdf": frozenset({".pdf"}),
    "text": frozenset({".txt", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv"}),
    "python": frozenset({".py", ".pyw", ".pyi"}),
    "code": frozenset(
        {
            ".py",
            ".pyw",
            ".pyi",
            ".js",
            ".mjs",
            ".cjs",
            ".ts",
            ".tsx",
            ".jsx",
            ".html",
            ".htm",
            ".css",
            ".scss",
            ".json",
            ".toml",
            ".yaml",
            ".yml",
            ".xml",
            ".sql",
            ".ps1",
            ".sh",
            ".bat",
            ".cmd",
            ".c",
            ".cpp",
            ".h",
            ".hpp",
            ".cs",
            ".java",
            ".go",
            ".rs",
        }
    ),
    "images": frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".tif", ".svg", ".ico"}),
    "videos": frozenset({".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".m4v"}),
    "audio": frozenset({".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".opus"}),
    "documents": frozenset({".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md"}),
    "spreadsheets": frozenset({".xls", ".xlsx", ".ods", ".csv"}),
    "presentations": frozenset({".ppt", ".pptx", ".odp"}),
    "archives": frozenset({".zip", ".7z", ".rar", ".tar", ".gz"}),
    "blender": frozenset({".blend", ".blend1"}),
}

FILE_TYPE_ALIASES: dict[str, str] = {
    "pdf": "pdf",
    "pdfs": "pdf",
    "text": "text",
    "txt": "text",
    "python": "python",
    "py": "python",
    "code": "code",
    "source": "code",
    "image": "images",
    "images": "images",
    "photo": "images",
    "photos": "images",
    "picture": "images",
    "pictures": "images",
    "video": "videos",
    "videos": "videos",
    "movie": "videos",
    "movies": "videos",
    "audio": "audio",
    "music": "audio",
    "song": "audio",
    "songs": "audio",
    "document": "documents",
    "documents": "documents",
    "doc": "documents",
    "docs": "documents",
    "spreadsheet": "spreadsheets",
    "spreadsheets": "spreadsheets",
    "excel": "spreadsheets",
    "presentation": "presentations",
    "presentations": "presentations",
    "ppt": "presentations",
    "slides": "presentations",
    "archive": "archives",
    "archives": "archives",
    "zip": "archives",
    "blender": "blender",
    "blend": "blender",
}


def normalize_extension(raw_extension: str) -> str:
    """Normalize '.pdf' or 'pdf' into canonical lowercase '.pdf'."""
    if not isinstance(raw_extension, str):
        raise FileControlError("INVALID_SEARCH_FILTER", "File extension must be a string.")
    cleaned = raw_extension.strip().lower()
    if cleaned.startswith("*."):
        cleaned = cleaned[1:]
    if not cleaned:
        raise FileControlError("INVALID_SEARCH_FILTER", "File extension cannot be empty.")
    if not cleaned.startswith("."):
        cleaned = f".{cleaned}"
    if any(ch in cleaned for ch in ("*", "?", "/", "\\", ":", "\x00")) or not _VALID_EXT_RE.match(cleaned):
        raise FileControlError(
            "INVALID_SEARCH_FILTER",
            f"Invalid file extension '{raw_extension}'.",
        )
    return cleaned


def resolve_file_type_extensions(file_type: str) -> frozenset[str]:
    """Resolve a semantic file-type group name to its lowercase extension set."""
    if not isinstance(file_type, str) or not file_type.strip():
        raise FileControlError("INVALID_SEARCH_FILTER", "File type filter must be a non-empty string.")
    key = file_type.strip().lower()
    canonical = FILE_TYPE_ALIASES.get(key, key)
    exts = FILE_TYPE_GROUPS.get(canonical)
    if exts is None:
        supported = ", ".join(sorted(FILE_TYPE_GROUPS))
        raise FileControlError(
            "INVALID_SEARCH_FILTER",
            f"Unknown file_type '{file_type}'. Supported groups: {supported}.",
        )
    return exts
