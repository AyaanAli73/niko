"""Destination construction, parent validation, source identity capture, and root containment."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import ApprovedRoot
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import FileObjectIdentity
from jarvis_lite.tools.file_control.path_validator import (
    is_remote_or_unc_path,
    is_within_root,
    validate_approved_subpath,
)
from jarvis_lite.tools.file_control.protected_paths import is_drive_root, is_protected_path
from jarvis_lite.tools.file_control.reparse_guard import (
    has_reparse_ancestor,
    inspect_path_reparse_state,
    inspect_stat_safety,
)


@dataclass(frozen=True)
class ResolvedParentTarget:
    root_abs: Path
    parent_abs: Path
    parent_relative: str
    parent_identity: FileObjectIdentity


@dataclass(frozen=True)
class ResolvedSourceTarget:
    root_abs: Path
    parent_abs: Path
    parent_relative: str
    parent_identity: FileObjectIdentity
    source_abs: Path
    source_relative: str
    source_identity: FileObjectIdentity
    nonempty_directory: bool = False


def inspect_object_identity(
    path: Path,
    *,
    expected_entry_type: str | None = None,
    allow_reparse: bool = False,
) -> tuple[FileObjectIdentity, os.stat_result]:
    """Capture non-following stat & object identity; reject symlinks, junctions, and cloud placeholders."""
    try:
        st = os.lstat(path)
    except FileNotFoundError as exc:
        raise FileMutationError("SOURCE_NOT_FOUND", f"Target '{path.name}' does not exist.") from exc
    except OSError as exc:
        raise FileMutationError("FILE_SHARING_VIOLATION", f"Cannot inspect '{path.name}': {type(exc).__name__}") from exc

    safety = inspect_stat_safety(st, exists=True)
    if safety.is_reparse_or_symlink and not allow_reparse:
        raise FileMutationError(
            "REPARSE_POINT_REJECTED",
            f"Target '{path.name}' is a symbolic link, junction, or reparse point (blocked).",
        )
    if safety.is_cloud_placeholder:
        raise FileMutationError(
            "REPARSE_POINT_REJECTED",
            f"Target '{path.name}' is an offline cloud placeholder and cannot be mutated safely.",
        )

    if stat.S_ISLNK(st.st_mode):
        etype = "symlink"
    elif stat.S_ISDIR(st.st_mode):
        etype = "directory"
    elif stat.S_ISREG(st.st_mode):
        etype = "file"
    else:
        etype = "unknown"

    if expected_entry_type and etype != expected_entry_type:
        raise FileMutationError(
            "SOURCE_TYPE_MISMATCH",
            f"Expected {expected_entry_type} for '{path.name}', but observed {etype}.",
        )

    ident = FileObjectIdentity.from_stat(
        st,
        entry_type=etype,
        is_reparse_or_symlink=safety.is_reparse_or_symlink,
    )
    return ident, st


def resolve_approved_parent(
    *,
    approved_root: ApprovedRoot,
    relative_parent: str,
    files_config: FilesConfig,
    project_root: Path | None = None,
) -> ResolvedParentTarget:
    """Resolve and validate an existing parent directory strictly inside approved_root (never creates parents)."""
    if approved_root.resolved_path is None:
        raise FileMutationError("PATH_OUTSIDE_APPROVED_ROOT", "Approved root has no resolved path.")
    root_abs = Path(os.path.abspath(str(approved_root.resolved_path)))

    if is_remote_or_unc_path(root_abs) and not files_config.mutations.allow_remote_mutations:
        raise FileMutationError("PATH_OUTSIDE_APPROVED_ROOT", "Remote or UNC mutations are blocked.")

    has_root_rep, _ = has_reparse_ancestor(root_abs)
    if has_root_rep:
        raise FileMutationError("REPARSE_POINT_REJECTED", "Approved root or ancestor contains a reparse point.")

    rel_clean = (relative_parent or "").strip().strip("\\/")
    if not rel_clean:
        parent_abs = root_abs
        parent_rel = ""
    else:
        # Reject traversal/absolute/ADS/UNC inside relative_parent strictly via Part 4.1 validator
        try:
            parent_abs = validate_approved_subpath(
                root_abs,
                rel_clean,
                project_root=project_root,
                allow_reparse_points=False,
            )
        except FileControlError as exc:
            code_map = {
                "REPARSE_POINT_SKIPPED": "REPARSE_POINT_REJECTED",
                "PROTECTED_PATH_BLOCKED": "PROTECTED_PATH",
                "PATH_TRAVERSAL_BLOCKED": "PATH_OUTSIDE_APPROVED_ROOT",
                "PATH_OUTSIDE_APPROVED_ROOTS": "PATH_OUTSIDE_APPROVED_ROOT",
            }
            raise FileMutationError(code_map.get(exc.error_code, "PATH_OUTSIDE_APPROVED_ROOT"), exc.message) from exc
        parent_rel = os.path.relpath(str(parent_abs), str(root_abs))

    if not os.path.lexists(parent_abs):
        raise FileMutationError(
            "PARENT_DIRECTORY_NOT_FOUND",
            f"Parent directory '{parent_rel or approved_root.root_id}' does not exist. Create parent directories explicitly first.",
        )

    parent_ident, _ = inspect_object_identity(parent_abs, expected_entry_type="directory")
    prot, prot_reason = is_protected_path(parent_abs, project_root=project_root, root_path=root_abs)
    if prot:
        raise FileMutationError("PROTECTED_PATH", prot_reason or "Parent directory is protected.")

    return ResolvedParentTarget(
        root_abs=root_abs,
        parent_abs=parent_abs,
        parent_relative=parent_rel,
        parent_identity=parent_ident,
    )


def build_destination_path(
    *,
    parent: ResolvedParentTarget,
    validated_name: str,
    project_root: Path | None = None,
) -> tuple[Path, str]:
    """Construct destination strictly as parent_abs / validated_name and recheck containment & protected status."""
    dest_abs = Path(os.path.abspath(str(parent.parent_abs / validated_name)))
    if os.path.normcase(str(dest_abs)) == os.path.normcase(str(parent.root_abs)) or is_drive_root(dest_abs):
        raise FileMutationError("ROOT_MUTATION_FORBIDDEN", "Cannot mutate an approved root directory or drive root.")

    if not is_within_root(dest_abs, parent.root_abs):
        raise FileMutationError("PATH_OUTSIDE_APPROVED_ROOT", "Destination falls outside approved search root.")

    prot, prot_reason = is_protected_path(dest_abs, project_root=project_root, root_path=parent.root_abs)
    if prot:
        raise FileMutationError("PROTECTED_PATH", prot_reason or "Destination targets a protected directory/name.")

    dest_rel = os.path.relpath(str(dest_abs), str(parent.root_abs))
    return dest_abs, dest_rel


def resolve_rename_source(
    *,
    approved_root: ApprovedRoot,
    source_relative_path: str,
    expected_entry_type: str,
    all_roots: list[ApprovedRoot],
    files_config: FilesConfig,
    project_root: Path | None = None,
) -> ResolvedSourceTarget:
    """Resolve and validate rename source and its parent strictly inside approved_root."""
    if approved_root.resolved_path is None:
        raise FileMutationError("PATH_OUTSIDE_APPROVED_ROOT", "Approved root has no resolved path.")
    root_abs = Path(os.path.abspath(str(approved_root.resolved_path)))

    rel_raw = (source_relative_path or "").strip()
    if not rel_raw or rel_raw in {".", "\\", "/"}:
        raise FileMutationError("ROOT_MUTATION_FORBIDDEN", "Cannot rename an approved root directory itself.")

    # Reject absolute path attempting cross-root escape cleanly
    try:
        source_abs = validate_approved_subpath(
            root_abs,
            rel_raw,
            project_root=project_root,
            allow_reparse_points=False,
        )
    except FileControlError as exc:
        code_map = {
            "REPARSE_POINT_SKIPPED": "REPARSE_POINT_REJECTED",
            "PROTECTED_PATH_BLOCKED": "PROTECTED_PATH",
            "PATH_TRAVERSAL_BLOCKED": "PATH_OUTSIDE_APPROVED_ROOT",
            "PATH_OUTSIDE_APPROVED_ROOTS": "PATH_OUTSIDE_APPROVED_ROOT",
        }
        raise FileMutationError(code_map.get(exc.error_code, "PATH_OUTSIDE_APPROVED_ROOT"), exc.message) from exc

    if os.path.normcase(str(source_abs)) == os.path.normcase(str(root_abs)):
        raise FileMutationError("ROOT_MUTATION_FORBIDDEN", "Approved root directory cannot be renamed.")

    source_ident, _ = inspect_object_identity(source_abs, expected_entry_type=expected_entry_type)
    parent_abs = source_abs.parent
    parent_rel = "" if os.path.normcase(str(parent_abs)) == os.path.normcase(str(root_abs)) else os.path.relpath(str(parent_abs), str(root_abs))
    parent_ident, _ = inspect_object_identity(parent_abs, expected_entry_type="directory")
    source_rel = os.path.relpath(str(source_abs), str(root_abs))

    nonempty = False
    if expected_entry_type == "directory":
        # Check if any other approved root is nested inside this folder
        for other in all_roots:
            if other.resolved_path is not None:
                other_abs = Path(os.path.abspath(str(other.resolved_path)))
                if is_within_root(other_abs, source_abs):
                    raise FileMutationError(
                        "ROOT_MUTATION_FORBIDDEN",
                        f"Cannot rename directory '{source_rel}' because it contains approved root '{other.root_id}'.",
                    )
        # Single-level bounded inspection for empty vs nonempty + immediate child reparse check
        try:
            with os.scandir(source_abs) as it:
                for idx, entry in enumerate(it):
                    nonempty = True
                    rep = inspect_path_reparse_state(Path(entry.path))
                    if rep.is_reparse_or_symlink or rep.is_cloud_placeholder:
                        raise FileMutationError(
                            "REPARSE_POINT_REJECTED",
                            f"Directory '{source_rel}' contains a reparse point or cloud placeholder and cannot be safely renamed.",
                        )
                    if idx >= 1000:
                        raise FileMutationError(
                            "NONEMPTY_FOLDER_UNSUPPORTED",
                            f"Directory '{source_rel}' has over 1000 immediate entries; bounded verification limit exceeded.",
                        )
        except FileMutationError:
            raise
        except OSError as exc:
            raise FileMutationError("FILE_SHARING_VIOLATION", f"Cannot inspect directory '{source_rel}': {type(exc).__name__}") from exc

    return ResolvedSourceTarget(
        root_abs=root_abs,
        parent_abs=parent_abs,
        parent_relative=parent_rel,
        parent_identity=parent_ident,
        source_abs=source_abs,
        source_relative=source_rel,
        source_identity=source_ident,
        nonempty_directory=nonempty,
    )
