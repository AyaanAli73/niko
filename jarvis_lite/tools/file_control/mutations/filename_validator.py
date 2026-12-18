"""Strict single-component Windows & Unicode filename validator and extension policy."""

from __future__ import annotations

import re

from jarvis_lite.config.schema import FilesMutationsConfig
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError

MAX_FILENAME_LENGTH = 255

_FORBIDDEN_WIN_CHARS_RE = re.compile(r'[<>:"/\\|?*]')

_RESERVED_DOS_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "COM2",
        "COM3",
        "COM4",
        "COM5",
        "COM6",
        "COM7",
        "COM8",
        "COM9",
        "LPT1",
        "LPT2",
        "LPT3",
        "LPT4",
        "LPT5",
        "LPT6",
        "LPT7",
        "LPT8",
        "LPT9",
    }
)

_BLOCKED_DANGEROUS_EXTENSIONS = frozenset(
    {
        ".exe",
        ".bat",
        ".cmd",
        ".ps1",
        ".psm1",
        ".vbs",
        ".vbe",
        ".jse",
        ".wsf",
        ".wsh",
        ".lnk",
        ".reg",
        ".msi",
        ".msp",
        ".dll",
        ".sys",
        ".scr",
        ".com",
        ".pif",
        ".cpl",
        ".hta",
        ".docm",
        ".xlsm",
        ".pptm",
    }
)


def validate_single_component_name(raw_name: str, *, item_label: str = "filename") -> str:
    """Validate a single file or folder name without sanitizing or altering Unicode characters."""
    if not isinstance(raw_name, str):
        raise FileMutationError("INVALID_FILENAME", f"Requested {item_label} must be a string.")
    if not raw_name.strip():
        raise FileMutationError("INVALID_FILENAME", f"Requested {item_label} cannot be empty or whitespace only.")

    # Do not strip trailing spaces silently: trailing dot/space violates Windows naming rules!
    if raw_name != raw_name.lstrip():
        # Strip leading whitespace only if someone had stray indentation? No, preserve exact rejection or strip leading?
        # Leading space is permitted in Windows, trailing space/dot is NOT! Still check leading/trailing carefully:
        name = raw_name.lstrip()
    else:
        name = raw_name

    if "\x00" in name or any(ord(ch) < 32 for ch in name):
        raise FileMutationError(
            "INVALID_FILENAME",
            f"Requested {item_label} contains null byte or control characters.",
        )

    if len(name) > MAX_FILENAME_LENGTH:
        raise FileMutationError(
            "INVALID_FILENAME",
            f"Requested {item_label} exceeds {MAX_FILENAME_LENGTH} characters.",
        )

    if "/" in name or "\\" in name:
        raise FileMutationError(
            "INVALID_FILENAME",
            f"Requested {item_label} must be a single name without path separators.",
        )

    if ":" in name:
        raise FileMutationError(
            "INVALID_FILENAME",
            f"Requested {item_label} contains forbidden ':' (drive or alternate data stream syntax).",
        )

    if name in {".", ".."} or ".." in name.split():
        raise FileMutationError(
            "INVALID_FILENAME",
            f"Parent traversal ('..') is forbidden inside {item_label}.",
        )

    if name.endswith(".") or name.endswith(" "):
        raise FileMutationError(
            "INVALID_FILENAME",
            f"Windows {item_label} cannot end with a trailing dot or space.",
        )

    if _FORBIDDEN_WIN_CHARS_RE.search(name):
        raise FileMutationError(
            "INVALID_FILENAME",
            f"Windows {item_label} contains forbidden character (< > : \" / \\ | ? *).",
        )

    base_stem = name.split(".", 1)[0].upper()
    if base_stem in _RESERVED_DOS_NAMES:
        raise FileMutationError(
            "RESERVED_FILENAME",
            f"Reserved Windows device name '{base_stem}' cannot be used as a {item_label}.",
        )

    return name


def validate_new_file_name_and_extension(
    raw_name: str,
    config: FilesMutationsConfig,
    *,
    default_text_extension: str | None = None,
) -> str:
    """Validate single filename and check allowed empty-file extensions against config."""
    name = validate_single_component_name(raw_name, item_label="filename")

    if "." not in name:
        if default_text_extension:
            ext = default_text_extension.lower()
            if not ext.startswith("."):
                ext = f".{ext}"
            name = f"{name}{ext}"
            # Re-check max length and DOS reserved stem
            name = validate_single_component_name(name, item_label="filename")
        else:
            raise FileMutationError(
                "UNSUPPORTED_FILE_EXTENSION",
                "Extensionless file creation is disabled; specify an allowed text extension such as .txt or .md.",
            )

    ext = "." + name.rsplit(".", 1)[1].lower()
    if ext in _BLOCKED_DANGEROUS_EXTENSIONS:
        raise FileMutationError(
            "UNSUPPORTED_FILE_EXTENSION",
            f"Creating executable, script, shortcut, or macro file extension '{ext}' is blocked.",
        )

    allowed_text = {e.lower() for e in config.allowed_text_extensions}
    allowed_source = {e.lower() for e in config.optional_source_extensions}

    if ext in allowed_text:
        return name
    if ext in allowed_source:
        if not config.allow_source_file_creation:
            raise FileMutationError(
                "UNSUPPORTED_FILE_EXTENSION",
                f"Source-code extension '{ext}' requires '[files.mutations].allow_source_file_creation = true'.",
                remediation="Enable allow_source_file_creation in configuration or use .txt / .md.",
            )
        return name

    supported = ", ".join(sorted(allowed_text | (allowed_source if config.allow_source_file_creation else set())))
    raise FileMutationError(
        "UNSUPPORTED_FILE_EXTENSION",
        f"File extension '{ext}' is not permitted in Part 4.2. Supported extensions: {supported}.",
    )


def resolve_rename_target_name(
    *,
    source_name: str,
    requested_new_name: str,
    is_directory: bool,
    config: FilesMutationsConfig,
) -> tuple[str, str | None]:
    """Validate rename destination name, preserve source extension if stem-only, and enforce extension policy."""
    validated = validate_single_component_name(
        requested_new_name,
        item_label="folder name" if is_directory else "filename",
    )
    if is_directory:
        return validated, None

    src_ext = ("." + source_name.rsplit(".", 1)[1].lower()) if "." in source_name else ""
    if "." not in validated and src_ext:
        candidate = validate_single_component_name(f"{validated}{src_ext}", item_label="filename")
        return candidate, f"Preserved existing file extension '{src_ext}'."

    dst_ext = ("." + validated.rsplit(".", 1)[1].lower()) if "." in validated else ""
    if dst_ext in _BLOCKED_DANGEROUS_EXTENSIONS:
        raise FileMutationError(
            "UNSUPPORTED_FILE_EXTENSION",
            f"Renaming into restricted executable or active extension '{dst_ext}' is blocked.",
        )

    if src_ext != dst_ext and not config.allow_extension_changes:
        raise FileMutationError(
            "EXTENSION_CHANGE_NOT_ALLOWED",
            f"Changing extension from '{src_ext or '(none)'}' to '{dst_ext or '(none)'}' is disabled because renaming does not convert file contents.",
            remediation="Specify the same extension or supply a stem name to preserve the existing extension.",
        )

    return validated, None
