"""Content-permission authorization and conservative plain-text file eligibility guards."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.config.schema import FilesConfig, FilesRootConfig
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import TextOperation
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import ApprovedRoot, RootApprovalState
from jarvis_lite.tools.file_control.mutations.models import FileObjectIdentity
from jarvis_lite.tools.file_control.path_validator import (
    is_remote_or_unc_path,
    is_within_root,
    validate_approved_subpath,
)
from jarvis_lite.tools.file_control.protected_paths import is_protected_path
from jarvis_lite.tools.file_control.reparse_guard import (
    FILE_ATTRIBUTE_READONLY,
    has_reparse_ancestor,
    inspect_stat_safety,
)
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry

FILE_ATTRIBUTE_ENCRYPTED = 0x00004000
FILE_ATTRIBUTE_COMPRESSED = 0x00000800

_SENSITIVE_FILENAMES = frozenset(
    {
        ".env",
        ".env.local",
        ".env.production",
        ".npmrc",
        ".pypirc",
        ".netrc",
        "id_rsa",
        "id_ed25519",
        "credentials.json",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
        "secrets.txt",
        "tokens.json",
        "cookies.txt",
        "ntuser.dat",
    }
)
_SENSITIVE_EXTENSIONS = frozenset({".pem", ".key", ".p12", ".pfx", ".kdbx", ".jks", ".crt"})

_OP_TO_ROOT_FLAG: dict[TextOperation, tuple[str, str]] = {
    TextOperation.READ_TEXT: ("allow_content_read", "TEXT_READ_PERMISSION_DENIED"),
    TextOperation.CREATE_TEXT: ("allow_create_file", "TEXT_WRITE_PERMISSION_DENIED"),
    TextOperation.INITIALIZE_TEXT: ("allow_content_initialize", "TEXT_WRITE_PERMISSION_DENIED"),
    TextOperation.APPEND_TEXT: ("allow_content_append", "TEXT_WRITE_PERMISSION_DENIED"),
    TextOperation.REPLACE_TEXT: ("allow_content_edit", "TEXT_WRITE_PERMISSION_DENIED"),
    TextOperation.REPLACE_CONTENT: ("allow_content_replace", "TEXT_REPLACEMENT_PERMISSION_DENIED"),
}


@dataclass(frozen=True)
class AuthorizedTextTarget:
    root: ApprovedRoot
    root_config: FilesRootConfig
    root_abs: Path
    parent_abs: Path
    target_abs: Path
    relative_path: str
    parent_identity: FileObjectIdentity
    file_identity: FileObjectIdentity | None


def authorize_text_operation(
    *,
    root_registry: ApprovedRootRegistry,
    files_config: FilesConfig,
    root_name: str,
    operation: TextOperation,
) -> tuple[ApprovedRoot, FilesRootConfig]:
    """Enforce separate read/initialize/append/edit/replace permissions per approved root."""
    tcfg = files_config.text
    if not files_config.enabled or not tcfg.enabled:
        raise TextControlError(
            "TEXT_FEATURE_DISABLED",
            "Text content operations are disabled in configuration ('[files.text].enabled = false').",
        )
    if operation == TextOperation.CREATE_TEXT and not files_config.mutations.enabled:
        raise TextControlError(
            "TEXT_WRITE_PERMISSION_DENIED",
            "Creating new text files requires '[files.mutations].enabled = true'.",
        )

    try:
        roots = root_registry.resolve_requested_roots(root_name)
    except FileControlError as exc:
        den_code = _OP_TO_ROOT_FLAG[operation][1]
        if exc.error_code in {"ROOT_NOT_APPROVED", "ROOT_APPROVAL_REQUIRED"}:
            raise TextControlError(den_code, exc.message, remediation=exc.remediation) from exc
        if exc.error_code in {"ROOT_INVALID", "PROTECTED_PATH_BLOCKED"}:
            raise TextControlError("PROTECTED_PATH", exc.message) from exc
        raise TextControlError("PATH_OUTSIDE_APPROVED_ROOT", exc.message) from exc

    if len(roots) != 1 or roots[0].resolved_path is None:
        raise TextControlError("PATH_OUTSIDE_APPROVED_ROOT", "Specify a single valid approved root.")
    root = roots[0]
    if root.approval_state != RootApprovalState.APPROVED or not root.is_searchable:
        raise TextControlError(_OP_TO_ROOT_FLAG[operation][1], f"Root '{root.root_id}' is not approved.")
    if root.is_remote_or_unc:
        raise TextControlError("PATH_OUTSIDE_APPROVED_ROOT", "Remote or UNC text operations are blocked.")

    rcfg = files_config.roots.get(root.root_id)
    if rcfg is None or not rcfg.approved:
        raise TextControlError(_OP_TO_ROOT_FLAG[operation][1], f"Root '{root.root_id}' is unapproved.")

    flag_name, err_code = _OP_TO_ROOT_FLAG[operation]
    allowed = bool(getattr(rcfg, flag_name, False))
    # allow_content_edit can authorize append/initialize only when specifically configured? No: keep strictly separate!
    if operation == TextOperation.CREATE_TEXT:
        allowed = bool(rcfg.allow_create_file and rcfg.allow_content_initialize)

    if not allowed:
        raise TextControlError(
            err_code,
            f"Root '{root.root_id}' lacks explicit permission '{flag_name}' for {operation.value}.",
            remediation=f"Set [files.roots.{root.root_id}].{flag_name} = true in trusted configuration.",
        )

    return root, rcfg


def check_text_extension_eligible(name: str, files_config: FilesConfig) -> str:
    """Verify filename extension against Part 4.3 plain-text and optional source allowlists."""
    low_name = name.strip().lower()
    if low_name in _SENSITIVE_FILENAMES or any(low_name.endswith(ext) for ext in _SENSITIVE_EXTENSIONS):
        raise TextControlError(
            "PROTECTED_PATH",
            f"File '{name}' matches a protected credential or secret pattern.",
        )
    if "." not in low_name:
        raise TextControlError(
            "TEXT_FILE_UNSUPPORTED",
            "Extensionless files are not eligible for plain-text editing.",
        )
    ext = "." + low_name.rsplit(".", 1)[1]
    tcfg = files_config.text
    allowed_text = {e.lower() for e in files_config.mutations.allowed_text_extensions}
    allowed_src = {e.lower() for e in files_config.mutations.optional_source_extensions}

    if ext in allowed_text:
        return ext
    if ext in allowed_src:
        if not tcfg.allow_source_file_editing:
            raise TextControlError(
                "TEXT_FILE_UNSUPPORTED",
                f"Editing source extension '{ext}' requires '[files.text].allow_source_file_editing = true'.",
            )
        return ext
    raise TextControlError(
        "TEXT_FILE_UNSUPPORTED",
        f"Extension '{ext}' is not supported for plain-text operations.",
    )


def validate_existing_text_target(
    *,
    root: ApprovedRoot,
    root_config: FilesRootConfig,
    relative_path: str,
    operation: TextOperation,
    files_config: FilesConfig,
    project_root: Path | None = None,
) -> AuthorizedTextTarget:
    """Resolve and strictly validate an existing approved plain-text file and its parent directory."""
    assert root.resolved_path is not None
    root_abs = Path(os.path.abspath(str(root.resolved_path)))
    if is_remote_or_unc_path(root_abs) or has_reparse_ancestor(root_abs)[0]:
        raise TextControlError("REPARSE_POINT_REJECTED", "Approved root failed local/reparse verification.")

    try:
        target_abs = validate_approved_subpath(
            root_abs,
            relative_path,
            project_root=project_root,
            allow_reparse_points=False,
        )
    except FileControlError as exc:
        code_map = {
            "REPARSE_POINT_SKIPPED": "REPARSE_POINT_REJECTED",
            "PROTECTED_PATH_BLOCKED": "PROTECTED_PATH",
        }
        raise TextControlError(code_map.get(exc.error_code, "PATH_OUTSIDE_APPROVED_ROOT"), exc.message) from exc

    if not is_within_root(target_abs, root_abs):
        raise TextControlError("PATH_OUTSIDE_APPROVED_ROOT", "Target lies outside approved root.")

    prot, p_reason = is_protected_path(target_abs, project_root=project_root, root_path=root_abs)
    if prot:
        raise TextControlError("PROTECTED_PATH", p_reason or "Target path is protected.")

    check_text_extension_eligible(target_abs.name, files_config)

    if not os.path.lexists(target_abs):
        raise TextControlError("SOURCE_NOT_FOUND", f"Target file '{relative_path}' does not exist.")

    try:
        st = os.lstat(target_abs)
        par_st = os.lstat(target_abs.parent)
    except OSError as exc:
        raise TextControlError("FILE_SHARING_VIOLATION", f"Cannot inspect target: {type(exc).__name__}") from exc

    safety = inspect_stat_safety(st, exists=True)
    if safety.is_reparse_or_symlink or safety.is_cloud_placeholder:
        raise TextControlError(
            "REPARSE_POINT_REJECTED",
            "Symbolic links, junctions, and offline cloud placeholders cannot be read or edited as local text.",
        )
    if not stat.S_ISREG(st.st_mode):
        raise TextControlError("TEXT_FILE_UNSUPPORTED", f"Target '{target_abs.name}' is not an ordinary file.")

    attrs = int(getattr(st, "st_file_attributes", 0) or 0)
    is_writing = operation != TextOperation.READ_TEXT
    if is_writing:
        if attrs & FILE_ATTRIBUTE_READONLY or safety.is_read_only:
            raise TextControlError("TEXT_METADATA_UNSUPPORTED", f"Target file '{target_abs.name}' has READONLY attribute.")
        if attrs & FILE_ATTRIBUTE_ENCRYPTED:
            raise TextControlError("TEXT_METADATA_UNSUPPORTED", f"Encrypted file '{target_abs.name}' cannot be atomically replaced safely.")
        if attrs & FILE_ATTRIBUTE_COMPRESSED:
            raise TextControlError("TEXT_METADATA_UNSUPPORTED", f"Compressed NTFS file '{target_abs.name}' requires preserving compression metadata.")

    ident = FileObjectIdentity.from_stat(st, entry_type="file", is_reparse_or_symlink=False)
    if is_writing and ident.is_hard_linked:
        raise TextControlError(
            "TEXT_METADATA_UNSUPPORTED",
            f"Target file '{target_abs.name}' has {ident.nlink} hard links; atomic replacement would break hard-link identity.",
        )

    par_ident = FileObjectIdentity.from_stat(par_st, entry_type="directory", is_reparse_or_symlink=False)
    rel_clean = os.path.relpath(str(target_abs), str(root_abs))
    return AuthorizedTextTarget(
        root=root,
        root_config=root_config,
        root_abs=root_abs,
        parent_abs=target_abs.parent,
        target_abs=target_abs,
        relative_path=rel_clean,
        parent_identity=par_ident,
        file_identity=ident,
    )
