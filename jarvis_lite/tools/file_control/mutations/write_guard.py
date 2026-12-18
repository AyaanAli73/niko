"""Separate write authorization guard over Part 4.1 read-approved roots."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.config.schema import FilesConfig, FilesRootConfig
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import ApprovedRoot, RootApprovalState
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOperation
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry


@dataclass(frozen=True)
class WriteAuthorizationResult:
    """Result of evaluating operation-specific write permissions on a target root."""

    root: ApprovedRoot
    root_config: FilesRootConfig
    operation: MutationOperation
    allowed: bool


_OP_FEATURE_FLAG: dict[MutationOperation, tuple[str, str]] = {
    MutationOperation.CREATE_FOLDER: ("allow_folder_creation", "Folder creation"),
    MutationOperation.CREATE_FILE: ("allow_empty_text_file_creation", "Empty file creation"),
    MutationOperation.RENAME_FILE: ("allow_file_rename", "File renaming"),
    MutationOperation.RENAME_FOLDER: ("allow_folder_rename", "Folder renaming"),
}

_ROOT_OP_FLAG: dict[MutationOperation, tuple[str, str]] = {
    MutationOperation.CREATE_FOLDER: ("allow_create_folder", "folder creation"),
    MutationOperation.CREATE_FILE: ("allow_create_file", "file creation"),
    MutationOperation.RENAME_FILE: ("allow_rename_file", "file rename"),
    MutationOperation.RENAME_FOLDER: ("allow_rename_folder", "folder rename"),
}


def authorize_root_mutation(
    *,
    root_registry: ApprovedRootRegistry,
    files_config: FilesConfig,
    root_name: str,
    operation: MutationOperation,
) -> WriteAuthorizationResult:
    """Enforce strict separation between read discovery approval and per-root write authorization."""
    mut_cfg = files_config.mutations
    if not files_config.enabled or not mut_cfg.enabled:
        raise FileMutationError(
            "FILE_WRITE_DISABLED",
            "Filesystem mutations are disabled in configuration ('[files.mutations].enabled = false').",
            remediation="Enable [files.mutations].enabled = true and grant explicit per-root write permissions.",
        )

    feat_attr, feat_label = _OP_FEATURE_FLAG[operation]
    if not bool(getattr(mut_cfg, feat_attr, False)):
        raise FileMutationError(
            "FILE_WRITE_DISABLED",
            f"{feat_label} is disabled in '[files.mutations].{feat_attr}'.",
        )

    try:
        roots = root_registry.resolve_requested_roots(root_name)
    except FileControlError as exc:
        if exc.error_code in {"ROOT_NOT_APPROVED", "ROOT_APPROVAL_REQUIRED"}:
            raise FileMutationError(
                "FILE_WRITE_PERMISSION_DENIED",
                exc.message,
                remediation=exc.remediation,
            ) from exc
        if exc.error_code in {"ROOT_INVALID", "PROTECTED_PATH_BLOCKED"}:
            raise FileMutationError(
                "PROTECTED_PATH" if "protected" in exc.message.lower() else "PATH_OUTSIDE_APPROVED_ROOT",
                exc.message,
            ) from exc
        if exc.error_code in {"ROOT_NOT_FOUND", "ROOT_UNAVAILABLE"}:
            raise FileMutationError("PATH_OUTSIDE_APPROVED_ROOT", exc.message) from exc
        raise FileMutationError("FILE_WRITE_PERMISSION_DENIED", exc.message) from exc

    if len(roots) != 1:
        raise FileMutationError("PATH_OUTSIDE_APPROVED_ROOT", "Exactly one approved target root must be specified.")

    approved_root = roots[0]
    if approved_root.approval_state != RootApprovalState.APPROVED or not approved_root.is_searchable:
        raise FileMutationError(
            "FILE_WRITE_PERMISSION_DENIED",
            f"Root '{approved_root.display_name}' is not in APPROVED live state.",
        )
    if approved_root.is_remote_or_unc and not mut_cfg.allow_remote_mutations:
        raise FileMutationError(
            "PATH_OUTSIDE_APPROVED_ROOT",
            "Remote or UNC root mutations are strictly forbidden.",
        )

    root_cfg = files_config.roots.get(approved_root.root_id)
    if root_cfg is None or not root_cfg.approved:
        raise FileMutationError(
            "FILE_WRITE_PERMISSION_DENIED",
            f"Root '{approved_root.root_id}' does not have an approved configuration entry.",
        )

    root_attr, op_desc = _ROOT_OP_FLAG[operation]
    if not bool(getattr(root_cfg, root_attr, False)):
        raise FileMutationError(
            "FILE_WRITE_PERMISSION_DENIED",
            f"Write permission '{root_attr}' is denied for approved root '{approved_root.root_id}' (read access does not authorize {op_desc}).",
            remediation=f"Set [files.roots.{approved_root.root_id}].{root_attr} = true only if you intend writes there.",
        )

    return WriteAuthorizationResult(
        root=approved_root,
        root_config=root_cfg,
        operation=operation,
        allowed=True,
    )
