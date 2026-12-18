"""Centralized Windows filesystem path validation and root containment checks."""

from __future__ import annotations

import ctypes
import os
import platform
import re
from pathlib import Path

from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.protected_paths import is_drive_root, is_protected_path
from jarvis_lite.tools.file_control.reparse_guard import has_reparse_ancestor

MAX_PATH_INPUT_LENGTH = 1024
MAX_SEGMENT_LENGTH = 255
_DRIVE_REMOTE = 4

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

_FORBIDDEN_SEGMENT_CHARS_RE = re.compile(r'[<>"|?*]')
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:$")


def is_remote_or_unc_path(raw_or_path: str | Path) -> bool:
    """Detect UNC paths, network prefixes, or Windows remote mapped drives."""
    raw = str(raw_or_path).strip()
    if raw.startswith("\\\\") or raw.startswith("//"):
        return True
    norm = os.path.abspath(raw)
    if norm.startswith("\\\\") or norm.startswith("//"):
        return True
    if platform.system() == "Windows" and len(norm) >= 3 and norm[1:3] in {":\\", ":/"}:
        root_drive = norm[:3]
        try:
            drive_type = int(ctypes.windll.kernel32.GetDriveTypeW(root_drive))
            if drive_type == _DRIVE_REMOTE:
                return True
        except (AttributeError, OSError):
            pass
    return False


def validate_raw_path_syntax(raw_path: str, *, allow_relative: bool = True) -> str:
    """Validate path string syntax against Windows traversal, ADS, UNC, device, and control-char vectors."""
    if not isinstance(raw_path, str):
        raise FileControlError("PATH_VALIDATION_FAILED", "Path input must be a string.")
    if not raw_path.strip():
        raise FileControlError("PATH_VALIDATION_FAILED", "Path cannot be empty.")
    cleaned = raw_path.lstrip()
    if len(cleaned) > MAX_PATH_INPUT_LENGTH:
        raise FileControlError(
            "PATH_VALIDATION_FAILED",
            f"Path exceeds maximum length of {MAX_PATH_INPUT_LENGTH} characters.",
        )
    if "\x00" in cleaned or any(ord(ch) < 32 for ch in cleaned):
        raise FileControlError("PATH_VALIDATION_FAILED", "Path contains null byte or control characters.")

    if cleaned.startswith("\\\\?\\") or cleaned.startswith("\\\\.\\") or cleaned.startswith("//?/"):
        raise FileControlError("PATH_TRAVERSAL_BLOCKED", "Windows device and extended-length namespaces are blocked.")
    if cleaned.startswith("\\\\") or cleaned.startswith("//"):
        raise FileControlError("PATH_TRAVERSAL_BLOCKED", "UNC and network share paths are blocked.")

    # Drive-relative paths like C:foo.txt (drive colon not followed by slash/backslash)
    if len(cleaned) >= 2 and cleaned[1] == ":" and (len(cleaned) == 2 or cleaned[2] not in {"\\", "/"}):
        raise FileControlError("PATH_VALIDATION_FAILED", "Drive-relative Windows paths are not permitted.")

    is_abs_drive = len(cleaned) >= 3 and cleaned[0].isalpha() and cleaned[1] == ":" and cleaned[2] in {"\\", "/"}
    if not allow_relative and not is_abs_drive:
        raise FileControlError("PATH_VALIDATION_FAILED", "Absolute Windows drive path is required.")

    # Reject Alternate Data Streams (`:` anywhere outside leading `X:`)
    rest = cleaned[2:] if is_abs_drive else cleaned
    if ":" in rest:
        raise FileControlError("PATH_VALIDATION_FAILED", "NTFS alternate data streams or colon syntax are blocked.")

    segments = [seg for seg in re.split(r"[\\/]+", cleaned) if seg != ""]
    for idx, seg in enumerate(segments):
        if idx == 0 and is_abs_drive and _DRIVE_PREFIX_RE.match(seg):
            continue
        if seg in {".", ".."} or ".." in seg.split():
            raise FileControlError("PATH_TRAVERSAL_BLOCKED", "Relative parent traversal ('..') is blocked.")
        if len(seg) > MAX_SEGMENT_LENGTH:
            raise FileControlError("PATH_VALIDATION_FAILED", f"Path segment exceeds {MAX_SEGMENT_LENGTH} characters.")
        if _FORBIDDEN_SEGMENT_CHARS_RE.search(seg):
            raise FileControlError("PATH_VALIDATION_FAILED", f"Invalid wildcard or forbidden character in segment '{seg}'.")
        if seg.endswith(".") or seg.endswith(" "):
            raise FileControlError("PATH_VALIDATION_FAILED", "Trailing dots or spaces in path segments are rejected.")
        base_name = seg.split(".", 1)[0].upper()
        if base_name in _RESERVED_DOS_NAMES:
            raise FileControlError("PATH_VALIDATION_FAILED", f"Reserved Windows device name '{base_name}' is blocked.")

    return cleaned


def is_within_root(candidate: Path, root: Path) -> bool:
    """Component-aware lexical containment check (prevents sibling prefix bypass like C:\\Root_Other)."""
    cand_norm = os.path.normcase(os.path.abspath(str(candidate)))
    root_norm = os.path.normcase(os.path.abspath(str(root)))
    try:
        common = os.path.commonpath([cand_norm, root_norm])
    except ValueError:
        return False
    if common != root_norm:
        return False

    cand_parts = Path(cand_norm).parts
    root_parts = Path(root_norm).parts
    return len(cand_parts) >= len(root_parts) and cand_parts[: len(root_parts)] == root_parts


def validate_approved_subpath(
    root_path: Path,
    raw_subpath: str,
    *,
    project_root: Path | None = None,
    allow_reparse_points: bool = False,
) -> Path:
    """Validate and resolve a relative subpath strictly inside root_path without crossing symlinks/junctions."""
    cleaned = validate_raw_path_syntax(raw_subpath, allow_relative=True)
    if Path(cleaned).is_absolute() or (len(cleaned) >= 2 and cleaned[1] == ":"):
        raise FileControlError(
            "PATH_OUTSIDE_APPROVED_ROOTS",
            "Subpath must be relative to the selected approved root.",
        )

    root_abs = Path(os.path.abspath(str(root_path)))
    candidate = Path(os.path.abspath(str(root_abs / cleaned)))

    if not is_within_root(candidate, root_abs):
        raise FileControlError(
            "PATH_OUTSIDE_APPROVED_ROOTS",
            "Resolved subpath falls outside the approved search root.",
        )

    protected, reason = is_protected_path(candidate, project_root=project_root, root_path=root_abs)
    if protected:
        raise FileControlError("PROTECTED_PATH_BLOCKED", reason or "Target subpath is inside a protected directory.")

    if not allow_reparse_points:
        has_rep, rep_node = has_reparse_ancestor(candidate, stop_at=root_abs)
        if has_rep:
            raise FileControlError(
                "REPARSE_POINT_SKIPPED",
                f"Symbolic link or junction encountered along subpath ('{rep_node.name if rep_node else ''}').",
            )

    return candidate


def validate_custom_root_candidate(
    raw_path: str,
    *,
    project_root: Path | None = None,
    allow_reparse_points: bool = False,
    allow_remote_roots: bool = False,
) -> Path:
    """Validate an explicit configured local directory root (never accepts drive roots or protected folders)."""
    cleaned = validate_raw_path_syntax(raw_path, allow_relative=False)
    candidate = Path(os.path.abspath(cleaned))

    if is_drive_root(candidate):
        raise FileControlError("ROOT_INVALID", "Drive roots cannot be configured as search roots.")
    if not allow_remote_roots and is_remote_or_unc_path(candidate):
        raise FileControlError("ROOT_INVALID", "Remote or UNC paths cannot be used as approved search roots.")
    protected, reason = is_protected_path(candidate, project_root=project_root)
    if protected:
        raise FileControlError("PROTECTED_PATH_BLOCKED", reason or "Configured root targets a protected directory.")
    if not allow_reparse_points:
        has_rep, _ = has_reparse_ancestor(candidate)
        if has_rep:
            raise FileControlError("ROOT_INVALID", "Root path or ancestor uses a symbolic link or directory junction.")
    return candidate


def safe_redact_path(
    path: str | Path | None,
    *,
    root_id: str | None = None,
    relative_path: str | None = None,
    include_personal_paths: bool = False,
) -> str:
    """Return path suitable for logs/diagnostics respecting privacy setting."""
    if path is None:
        return ""
    if include_personal_paths:
        return str(path)
    if root_id and relative_path is not None:
        return f"<{root_id}>/{relative_path}"
    return Path(str(path)).name or "<redacted>"
