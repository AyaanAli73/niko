"""Typed data models for bounded text reading, version checks, backups, edits, and receipts."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from jarvis_lite.tools.file_control.mutations.models import FileObjectIdentity


class TextOperation(str, Enum):
    READ_TEXT = "read_text"
    CREATE_TEXT = "create_text"
    INITIALIZE_TEXT = "initialize_text"
    APPEND_TEXT = "append_text"
    REPLACE_TEXT = "replace_text"
    REPLACE_CONTENT = "replace_content"


class NewlineStyle(str, Enum):
    LF = "LF"
    CRLF = "CRLF"
    CR = "CR"
    MIXED = "MIXED"
    NONE = "NONE"


class OccurrencePolicy(str, Enum):
    UNSPECIFIED = "unspecified"
    FIRST = "first"
    SPECIFIC_INDEX = "specific_index"
    ALL_EXPLICITLY_REQUESTED = "all"


class TextEditOutcome(str, Enum):
    TEXT_READ_VERIFIED = "TEXT_READ_VERIFIED"
    TEXT_CREATED_VERIFIED = "TEXT_CREATED_VERIFIED"
    TEXT_INITIALIZED_VERIFIED = "TEXT_INITIALIZED_VERIFIED"
    TEXT_EDIT_VERIFIED = "TEXT_EDIT_VERIFIED"
    NO_CONTENT_CHANGE = "NO_CONTENT_CHANGE"
    TEXT_WRITE_SUBMITTED_UNVERIFIED = "TEXT_WRITE_SUBMITTED_UNVERIFIED"
    PARTIAL_EXECUTION = "PARTIAL_EXECUTION"
    DESTINATION_COLLISION = "DESTINATION_COLLISION"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CANCELLED_BEFORE_COMMIT = "CANCELLED_BEFORE_COMMIT"
    CANCELLED_AFTER_COMMIT = "CANCELLED_AFTER_COMMIT"
    FAILED = "FAILED"


@dataclass(frozen=True)
class TextContentVersion:
    """Immutable observed byte/encoding version of a plain-text file."""

    version_id: str
    root_id: str
    relative_path: str
    file_identity: FileObjectIdentity
    parent_identity: FileObjectIdentity
    size_bytes: int
    modified_at_ns: int | None
    content_sha256: str
    encoding: str
    bom_present: bool
    newline_style: NewlineStyle
    ends_with_newline: bool
    observed_at: str
    expires_at: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "version_id": self.version_id,
            "root_id": self.root_id,
            "relative_path": self.relative_path,
            "file_identity": self.file_identity.to_dict(),
            "parent_identity": self.parent_identity.to_dict(),
            "size_bytes": self.size_bytes,
            "modified_at_ns": self.modified_at_ns,
            "content_sha256": self.content_sha256,
            "encoding": self.encoding,
            "bom_present": self.bom_present,
            "newline_style": self.newline_style.value,
            "ends_with_newline": self.ends_with_newline,
            "observed_at": self.observed_at,
        }


@dataclass(frozen=True)
class TextReadResult:
    """Result of bounded plain-text read without persisting sensitive payloads."""

    root_id: str
    relative_path: str
    content: str
    encoding: str
    bom_present: bool
    newline_style: NewlineStyle
    size_bytes: int
    character_count: int
    truncated: bool
    version: TextContentVersion
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "root_id": self.root_id,
            "relative_path": self.relative_path,
            "content": self.content,
            "encoding": self.encoding,
            "bom_present": self.bom_present,
            "newline_style": self.newline_style.value,
            "size_bytes": self.size_bytes,
            "character_count": self.character_count,
            "truncated": self.truncated,
            "version": self.version.to_dict(),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class TextEditPreview:
    """Bounded deterministic summary & unified diff preview for an edit plan."""

    original_char_count: int
    proposed_char_count: int
    original_size_bytes: int
    resulting_size_bytes: int
    matched_count: int
    changed_lines: int
    diff_preview: str
    diff_truncated: bool
    encoding: str
    newline_style: str
    backup_required: bool
    confirmation_required: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BackupRecord:
    """Verified original-byte backup evidence stored inside app backup directory."""

    backup_id: str
    root_id: str
    source_relative_path: str
    backup_relative_path: str
    backup_abs_path: Path
    size_bytes: int
    sha256: str
    created_at: str
    verified: bool

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "backup_id": self.backup_id,
            "root_id": self.root_id,
            "source_relative_path": self.source_relative_path,
            "backup_relative_path": self.backup_relative_path,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "created_at": self.created_at,
            "verified": self.verified,
        }


@dataclass(frozen=True)
class TextEditPlan:
    """Validated edit plan holding original bytes/version and proposed bytes (in memory only)."""

    plan_id: str
    request_id: str
    operation: TextOperation
    root_id: str
    relative_path: str
    source_version: TextContentVersion | None
    original_bytes: bytes | None
    resulting_bytes: bytes
    resulting_text: str
    encoding: str
    bom_present: bool
    newline_style: NewlineStyle
    no_change: bool
    backup_required: bool
    confirmation_required: bool
    preview: TextEditPreview
    expires_at: float
    resolved_root_path: Path
    resolved_parent_path: Path
    resolved_target_path: Path
    warnings: tuple[str, ...] = ()

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "request_id": self.request_id,
            "operation": self.operation.value,
            "root_id": self.root_id,
            "relative_path": self.relative_path,
            "source_version": self.source_version.to_dict() if self.source_version else None,
            "encoding": self.encoding,
            "bom_present": self.bom_present,
            "newline_style": self.newline_style.value,
            "no_change": self.no_change,
            "backup_required": self.backup_required,
            "confirmation_required": self.confirmation_required,
            "preview": self.preview.to_dict(),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class TextEditReceipt:
    """Bounded, session-local audit record for completed or partial text edits."""

    receipt_id: str
    request_id: str
    operation: TextOperation
    root_id: str
    relative_path: str
    source_version_id: str | None
    destination_version: TextContentVersion | None
    backup_reference: dict[str, Any] | None
    mutation_submitted: bool
    verification_status: str
    side_effect_possible: bool
    completed_at: str
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "request_id": self.request_id,
            "operation": self.operation.value,
            "root_id": self.root_id,
            "relative_path": self.relative_path,
            "source_version_id": self.source_version_id,
            "destination_version": self.destination_version.to_dict() if self.destination_version else None,
            "backup_reference": dict(self.backup_reference) if self.backup_reference else None,
            "mutation_submitted": self.mutation_submitted,
            "verification_status": self.verification_status,
            "side_effect_possible": self.side_effect_possible,
            "completed_at": self.completed_at,
            "warnings": list(self.warnings),
        }
