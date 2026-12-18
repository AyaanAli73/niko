"""Read-only mutation preflight planning (validates auth, paths, identity, collisions, confirmation)."""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.file_control.mutations.collision_detector import CollisionDetector
from jarvis_lite.tools.file_control.mutations.destination_resolver import (
    build_destination_path,
    resolve_approved_parent,
    resolve_rename_source,
)
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.filename_validator import (
    resolve_rename_target_name,
    validate_new_file_name_and_extension,
    validate_single_component_name,
)
from jarvis_lite.tools.file_control.mutations.models import (
    MutationOperation,
    MutationPreflightResult,
)
from jarvis_lite.tools.file_control.mutations.write_guard import authorize_root_mutation
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry


def run_creation_preflight(
    *,
    request_id: str,
    operation: MutationOperation,
    root_name: str,
    relative_parent: str,
    name: str,
    files_config: FilesConfig,
    root_registry: ApprovedRootRegistry,
    project_root: Path | None = None,
    default_text_extension: str | None = None,
) -> MutationPreflightResult:
    """Execute read-only preflight planning for folder or empty file creation."""
    auth = authorize_root_mutation(
        root_registry=root_registry,
        files_config=files_config,
        root_name=root_name,
        operation=operation,
    )

    if operation == MutationOperation.CREATE_FOLDER:
        validated_name = validate_single_component_name(name, item_label="folder name")
    else:
        validated_name = validate_new_file_name_and_extension(
            name,
            files_config.mutations,
            default_text_extension=default_text_extension,
        )

    parent = resolve_approved_parent(
        approved_root=auth.root,
        relative_parent=relative_parent,
        files_config=files_config,
        project_root=project_root,
    )
    dest_abs, dest_rel = build_destination_path(
        parent=parent,
        validated_name=validated_name,
        project_root=project_root,
    )
    collision = CollisionDetector.check_destination(
        parent_dir=parent.parent_abs,
        destination_path=dest_abs,
        requested_name=validated_name,
    )
    expires = time.monotonic() + max(5.0, float(files_config.mutations.preflight_timeout_seconds) * 10.0)

    if collision.collision_detected:
        return MutationPreflightResult(
            preflight_id=uuid.uuid4().hex[:12],
            request_id=request_id,
            operation=operation,
            root_id=auth.root.root_id,
            normalized_relative_destination=dest_rel,
            parent_relative_path=parent.parent_relative,
            source_reference=None,
            source_identity=None,
            parent_identity=parent.parent_identity,
            permission_granted=True,
            collision_detected=True,
            collision_reason=collision.reason,
            confirmation_required=False,
            nonempty_folder=False,
            eligible=False,
            warnings=(),
            error_code=collision.error_code or "DESTINATION_ALREADY_EXISTS",
            message=collision.reason or "Destination already exists.",
            expires_at=expires,
            resolved_root_path=parent.root_abs,
            resolved_parent_path=parent.parent_abs,
            resolved_destination_path=dest_abs,
            validated_name=validated_name,
        )

    return MutationPreflightResult(
        preflight_id=uuid.uuid4().hex[:12],
        request_id=request_id,
        operation=operation,
        root_id=auth.root.root_id,
        normalized_relative_destination=dest_rel,
        parent_relative_path=parent.parent_relative,
        source_reference=None,
        source_identity=None,
        parent_identity=parent.parent_identity,
        permission_granted=True,
        collision_detected=False,
        collision_reason=None,
        confirmation_required=False,
        nonempty_folder=False,
        eligible=True,
        warnings=(),
        error_code=None,
        message=f"Preflight eligible for {operation.value}: {auth.root.root_id}/{dest_rel}.",
        expires_at=expires,
        resolved_root_path=parent.root_abs,
        resolved_parent_path=parent.parent_abs,
        resolved_destination_path=dest_abs,
        validated_name=validated_name,
    )


def run_rename_preflight(
    *,
    request_id: str,
    operation: MutationOperation,
    root_name: str,
    source_relative_path: str,
    source_reference: str,
    new_name: str,
    expected_entry_type: str,
    files_config: FilesConfig,
    root_registry: ApprovedRootRegistry,
    project_root: Path | None = None,
) -> MutationPreflightResult:
    """Execute read-only preflight planning for same-parent file or folder renaming."""
    if "/" in new_name or "\\" in new_name:
        raise FileMutationError(
            "CROSS_DIRECTORY_MOVE_UNSUPPORTED",
            "Cross-directory moves are unsupported; provide only a single new filename or folder name.",
        )

    auth = authorize_root_mutation(
        root_registry=root_registry,
        files_config=files_config,
        root_name=root_name,
        operation=operation,
    )
    all_roots = root_registry.list_roots()
    src = resolve_rename_source(
        approved_root=auth.root,
        source_relative_path=source_relative_path,
        expected_entry_type=expected_entry_type,
        all_roots=all_roots,
        files_config=files_config,
        project_root=project_root,
    )

    warnings: list[str] = []
    if src.source_identity.is_hard_linked:
        warnings.append(
            f"Source file has link count {src.source_identity.nlink}; renaming changes only this directory entry."
        )

    validated_new_name, ext_note = resolve_rename_target_name(
        source_name=src.source_abs.name,
        requested_new_name=new_name,
        is_directory=(expected_entry_type == "directory"),
        config=files_config.mutations,
    )
    if ext_note:
        warnings.append(ext_note)

    parent_target = resolve_approved_parent(
        approved_root=auth.root,
        relative_parent=src.parent_relative,
        files_config=files_config,
        project_root=project_root,
    )
    dest_abs, dest_rel = build_destination_path(
        parent=parent_target,
        validated_name=validated_new_name,
        project_root=project_root,
    )
    collision = CollisionDetector.check_destination(
        parent_dir=src.parent_abs,
        destination_path=dest_abs,
        requested_name=validated_new_name,
        source_path=src.source_abs,
        allow_case_only_same_source=files_config.mutations.allow_case_only_rename,
    )
    mut_cfg = files_config.mutations
    conf_req = bool(
        mut_cfg.require_rename_confirmation
        or (src.nonempty_directory and mut_cfg.require_nonempty_folder_confirmation)
    )
    expires = time.monotonic() + max(5.0, float(mut_cfg.preflight_timeout_seconds) * 10.0)

    if collision.collision_detected:
        return MutationPreflightResult(
            preflight_id=uuid.uuid4().hex[:12],
            request_id=request_id,
            operation=operation,
            root_id=auth.root.root_id,
            normalized_relative_destination=dest_rel,
            parent_relative_path=src.parent_relative,
            source_reference=source_reference,
            source_identity=src.source_identity,
            parent_identity=src.parent_identity,
            permission_granted=True,
            collision_detected=True,
            collision_reason=collision.reason,
            confirmation_required=False,
            nonempty_folder=src.nonempty_directory,
            eligible=False,
            warnings=tuple(warnings),
            error_code=collision.error_code or "DESTINATION_COLLISION",
            message=collision.reason or "Destination already exists.",
            expires_at=expires,
            resolved_root_path=src.root_abs,
            resolved_parent_path=src.parent_abs,
            resolved_source_path=src.source_abs,
            resolved_destination_path=dest_abs,
            validated_name=validated_new_name,
        )

    return MutationPreflightResult(
        preflight_id=uuid.uuid4().hex[:12],
        request_id=request_id,
        operation=operation,
        root_id=auth.root.root_id,
        normalized_relative_destination=dest_rel,
        parent_relative_path=src.parent_relative,
        source_reference=source_reference,
        source_identity=src.source_identity,
        parent_identity=src.parent_identity,
        permission_granted=True,
        collision_detected=False,
        collision_reason=None,
        confirmation_required=conf_req,
        nonempty_folder=src.nonempty_directory,
        eligible=True,
        warnings=tuple(warnings),
        error_code=None,
        message=f"Preflight eligible for {operation.value}: {auth.root.root_id}/{src.source_relative} -> {validated_new_name}.",
        expires_at=expires,
        resolved_root_path=src.root_abs,
        resolved_parent_path=src.parent_abs,
        resolved_source_path=src.source_abs,
        resolved_destination_path=dest_abs,
        validated_name=validated_new_name,
    )
