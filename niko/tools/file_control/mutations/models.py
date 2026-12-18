"""Typed request, identity, preflight, outcome, and receipt models for Part 4.2 mutations."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class MutationOperation(str, Enum):
    CREATE_FOLDER = "create_folder"
    CREATE_FILE = "create_file"
    RENAME_FILE = "rename_file"
    RENAME_FOLDER = "rename_folder"


class MutationOutcome(str, Enum):
    FOLDER_CREATED_VERIFIED = "FOLDER_CREATED_VERIFIED"
    FILE_CREATED_VERIFIED = "FILE_CREATED_VERIFIED"
    FILE_RENAMED_VERIFIED = "FILE_RENAMED_VERIFIED"
    FOLDER_RENAMED_VERIFIED = "FOLDER_RENAMED_VERIFIED"
    MUTATION_SUBMITTED_UNVERIFIED = "MUTATION_SUBMITTED_UNVERIFIED"
    PARTIAL_EXECUTION = "PARTIAL_EXECUTION"
    DESTINATION_COLLISION = "DESTINATION_COLLISION"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CANCELLED_BEFORE_MUTATION = "CANCELLED_BEFORE_MUTATION"
    CANCELLED_AFTER_MUTATION = "CANCELLED_AFTER_MUTATION"
    NO_CHANGE = "NO_CHANGE"
    FAILED = "FAILED"


@dataclass(frozen=True)
class FileObjectIdentity:
    """Observed non-following filesystem identity snapshot for source/parent/destination checks."""

    entry_type: str  # "file", "directory", "symlink", "unknown"
    device_id: int | None
    file_index: int | None
    size_bytes: int | None
    modified_ns: int | None
    nlink: int | None
    is_hard_linked: bool
    is_reparse_or_symlink: bool = False

    def matches_same_object(self, other: "FileObjectIdentity | None") -> bool:
        if other is None or self.entry_type != other.entry_type:
            return False
        if self.device_id is not None and other.device_id is not None and self.file_index is not None and other.file_index is not None:
            if self.file_index != 0 and other.file_index != 0:
                return self.device_id == other.device_id and self.file_index == other.file_index
        # Fallback when platform/filesystem reports zero file_index
        return self.modified_ns == other.modified_ns and self.size_bytes == other.size_bytes

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_stat(
        cls,
        st: os.stat_result,
        *,
        entry_type: str,
        is_reparse_or_symlink: bool = False,
    ) -> "FileObjectIdentity":
        nlink = getattr(st, "st_nlink", None)
        dev = getattr(st, "st_dev", None)
        ino = getattr(st, "st_ino", None)
        sz = int(st.st_size) if entry_type == "file" else None
        mtime_ns = getattr(st, "st_mtime_ns", None)
        return cls(
            entry_type=entry_type,
            device_id=int(dev) if dev is not None else None,
            file_index=int(ino) if ino is not None else None,
            size_bytes=sz,
            modified_ns=int(mtime_ns) if mtime_ns is not None else None,
            nlink=int(nlink) if nlink is not None else None,
            is_hard_linked=bool(entry_type == "file" and nlink is not None and nlink > 1),
            is_reparse_or_symlink=is_reparse_or_symlink,
        )


@dataclass(frozen=True)
class CreateFolderRequest:
    request_id: str
    root_id: str
    name: str
    relative_parent: str = ""
    dry_run: bool = False


@dataclass(frozen=True)
class CreateFileRequest:
    request_id: str
    root_id: str
    name: str
    relative_parent: str = ""
    dry_run: bool = False


@dataclass(frozen=True)
class RenameRequest:
    request_id: str
    root_id: str | None
    source_relative_path: str | None
    snapshot_index: int | None
    snapshot_id: str | None
    new_name: str
    expected_entry_type: str  # "file" or "directory"
    dry_run: bool = False


@dataclass(frozen=True)
class MutationPreflightResult:
    """Read-only preflight plan prior to confirmation and mutation execution."""

    preflight_id: str
    request_id: str
    operation: MutationOperation
    root_id: str
    normalized_relative_destination: str
    parent_relative_path: str
    source_reference: str | None
    source_identity: FileObjectIdentity | None
    parent_identity: FileObjectIdentity | None
    permission_granted: bool
    collision_detected: bool
    collision_reason: str | None
    confirmation_required: bool
    nonempty_folder: bool
    eligible: bool
    warnings: tuple[str, ...]
    error_code: str | None
    message: str
    expires_at: float
    # Internal resolved paths retained strictly in memory for bound execution
    resolved_root_path: Path | None = None
    resolved_parent_path: Path | None = None
    resolved_source_path: Path | None = None
    resolved_destination_path: Path | None = None
    validated_name: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "preflight_id": self.preflight_id,
            "request_id": self.request_id,
            "operation": self.operation.value,
            "root_id": self.root_id,
            "normalized_relative_destination": self.normalized_relative_destination,
            "parent_relative_path": self.parent_relative_path,
            "source_reference": self.source_reference,
            "source_identity": self.source_identity.to_dict() if self.source_identity else None,
            "parent_identity": self.parent_identity.to_dict() if self.parent_identity else None,
            "permission_granted": self.permission_granted,
            "collision_detected": self.collision_detected,
            "collision_reason": self.collision_reason,
            "confirmation_required": self.confirmation_required,
            "nonempty_folder": self.nonempty_folder,
            "eligible": self.eligible,
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "message": self.message,
            "expires_at": self.expires_at,
        }


@dataclass(frozen=True)
class MutationReceipt:
    """Bounded, session-local audit & future-undo evidence record (never contains secrets/file contents)."""

    mutation_id: str
    request_id: str
    operation: MutationOperation
    root_id: str
    source_relative_path: str | None
    destination_relative_path: str
    source_identity_before: FileObjectIdentity | None
    destination_identity_after: FileObjectIdentity | None
    mutation_submitted: bool
    verification_status: str  # VERIFIED, UNVERIFIED, PARTIAL, NOT_SUBMITTED, FAILED
    side_effect_possible: bool
    completed_at: str
    undo_candidate: bool
    undo_metadata: dict[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "mutation_id": self.mutation_id,
            "request_id": self.request_id,
            "operation": self.operation.value,
            "root_id": self.root_id,
            "source_relative_path": self.source_relative_path,
            "destination_relative_path": self.destination_relative_path,
            "source_identity_before": self.source_identity_before.to_dict() if self.source_identity_before else None,
            "destination_identity_after": self.destination_identity_after.to_dict() if self.destination_identity_after else None,
            "mutation_submitted": self.mutation_submitted,
            "verification_status": self.verification_status,
            "side_effect_possible": self.side_effect_possible,
            "completed_at": self.completed_at,
            "undo_candidate": self.undo_candidate,
            "undo_metadata": dict(self.undo_metadata),
            "warnings": list(self.warnings),
        }
