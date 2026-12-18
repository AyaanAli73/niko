"""Protected system, user-credential, browser-profile, and JARVIS-private directory policy."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_PROTECTED_SEGMENT_NAMES = frozenset(
    {
        "$recycle.bin",
        "system volume information",
        "recovery",
        "msocache",
        "perflogs",
        ".ssh",
        ".gnupg",
        ".aws",
        ".azure",
        ".kube",
        ".docker",
        ".git",
        ".hg",
        ".svn",
        "appdata",
        "application data",
        "local settings",
        "personal vault",
    }
)

_BROWSER_PROFILE_SUBPATHS = (
    ("google", "chrome", "user data"),
    ("microsoft", "edge", "user data"),
    ("mozilla", "firefox", "profiles"),
    ("brave-browser", "user data"),
)


def _norm(value: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(value))).rstrip("\\/")


def _is_under_or_equal(candidate_norm: str, prefix_norm: str) -> bool:
    if not prefix_norm:
        return False
    return candidate_norm == prefix_norm or candidate_norm.startswith(prefix_norm + "\\") or candidate_norm.startswith(prefix_norm + "/")


def is_drive_root(path: Path) -> bool:
    """Return True if path represents a drive root (e.g. C:\\) or filesystem root."""
    norm = os.path.normcase(os.path.abspath(str(path)))
    if len(norm) == 3 and norm[1:3] in {":\\", ":/"}:
        return True
    if norm in {"/", "\\"}:
        return True
    return path.parent == path


def is_protected_path(
    path: Path,
    *,
    project_root: Path | None = None,
    root_path: Path | None = None,
) -> tuple[bool, str | None]:
    """Check whether path targets or sits inside a protected Windows, credential, browser, or JARVIS-internal path."""
    if is_drive_root(path):
        return True, "Full drive root access is prohibited."

    cand_norm = _norm(path)
    temp_root_norm = _norm(tempfile.gettempdir())
    under_temp = _is_under_or_equal(cand_norm, temp_root_norm)

    if root_path is not None:
        try:
            rel_parts = Path(os.path.abspath(str(path))).relative_to(Path(os.path.abspath(str(root_path)))).parts
            parts_to_check = [part.strip().lower() for part in rel_parts if part]
        except ValueError:
            parts_to_check = [part.strip().lower() for part in path.parts if part]
    else:
        parts_to_check = [part.strip().lower() for part in path.parts if part]

    # OS and program directories
    sys_root = _norm(os.environ.get("SystemRoot", r"C:\Windows"))
    win_dir = _norm(os.environ.get("WINDIR", r"C:\Windows"))
    prog_files = _norm(os.environ.get("ProgramFiles", r"C:\Program Files"))
    prog_files_x86 = _norm(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    prog_data = _norm(os.environ.get("ProgramData", r"C:\ProgramData"))
    for sys_prefix, label in (
        (sys_root, "Windows system directory"),
        (win_dir, "Windows system directory"),
        (prog_files, "Program Files directory"),
        (prog_files_x86, "Program Files (x86) directory"),
        (prog_data, "ProgramData directory"),
        (os.path.normcase(r"c:\users"), "Users root directory (must be scoped to specific user folder)"),
    ):
        if sys_prefix == os.path.normcase(r"c:\users"):
            if cand_norm == sys_prefix:
                return True, label
        elif _is_under_or_equal(cand_norm, sys_prefix):
            return True, f"Protected {label} is blocked."

    # Raw user profile root itself (C:\Users\<user>) must never be scanned broadly
    user_profile = os.environ.get("USERPROFILE")
    if user_profile and cand_norm == _norm(user_profile):
        return True, "Broad user profile directory cannot be approved as a search root."
    home_norm = _norm(Path.home())
    if cand_norm == home_norm:
        return True, "Broad user home directory cannot be approved as a search root."

    # Block AppData broadly while still permitting OS temp workspaces when checking ancestor paths
    if root_path is None:
        for env_key in ("APPDATA", "LOCALAPPDATA"):
            env_val = os.environ.get(env_key)
            if env_val and _is_under_or_equal(cand_norm, _norm(env_val)) and not under_temp:
                return True, "Protected AppData directory is blocked."

    # Protected directory/file segment names
    for seg in parts_to_check:
        if seg == "appdata" and under_temp and root_path is None:
            continue
        if seg in _PROTECTED_SEGMENT_NAMES:
            return True, f"Protected directory or credential store segment '{seg}' is blocked."
        if seg in {"ntuser.dat", "ntuser.dat.log1", "ntuser.dat.log2"}:
            return True, "Windows registry hive file is protected."

    # Browser profile directories if encountered inside any custom root
    for chain in _BROWSER_PROFILE_SUBPATHS:
        chain_len = len(chain)
        for i in range(0, max(0, len(parts_to_check) - chain_len + 1)):
            if tuple(parts_to_check[i : i + chain_len]) == chain:
                return True, "Browser user profile data directory is protected."

    # JARVIS Lite internal private config/data/logs/venv when a custom root wraps the workspace
    if project_root is not None:
        proj_norm = _norm(project_root)
        for private_rel in ("config", "data", "logs", ".venv", ".git"):
            priv_norm = os.path.join(proj_norm, os.path.normcase(private_rel))
            if _is_under_or_equal(cand_norm, priv_norm):
                return True, f"JARVIS Lite internal directory '{private_rel}' is protected."

    return False, None
