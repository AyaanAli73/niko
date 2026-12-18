"""Typed data contracts for Part 4.4 document resolution, opening, metadata, and PDF extraction."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from jarvis_lite.tools.file_control.mutations.models import FileObjectIdentity


class DocumentType(str, Enum):
    PDF = "PDF"
    PLAIN_TEXT = "PLAIN_TEXT"
    MARKDOWN = "MARKDOWN"
    SOURCE_CODE = "SOURCE_CODE"
    UNSUPPORTED = "UNSUPPORTED"


class SelectionSource(str, Enum):
    EXPLICIT_APPROVED_PATH = "EXPLICIT_APPROVED_PATH"
    FILE_SEARCH_RESULT = "FILE_SEARCH_RESULT"
    TEMPORARY_FILE_ID = "TEMPORARY_FILE_ID"
    CURRENT_DOCUMENT_CONTEXT = "CURRENT_DOCUMENT_CONTEXT"


class DocumentOpenOutcome(str, Enum):
    DOCUMENT_OPEN_VERIFIED = "DOCUMENT_OPEN_VERIFIED"
    DOCUMENT_ACTIVATION_REQUESTED = "DOCUMENT_ACTIVATION_REQUESTED"
    DOCUMENT_OPEN_UNVERIFIED = "DOCUMENT_OPEN_UNVERIFIED"
    VIEWER_NOT_AVAILABLE = "VIEWER_NOT_AVAILABLE"
    DOCUMENT_ASSOCIATION_UNVERIFIED = "DOCUMENT_ASSOCIATION_UNVERIFIED"
    DOCUMENT_OPEN_FAILED = "DOCUMENT_OPEN_FAILED"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"


class PageExtractionStatus(str, Enum):
    TEXT_EXTRACTED = "TEXT_EXTRACTED"
    EMPTY_TEXT = "EMPTY_TEXT"
    PARTIAL_TEXT = "PARTIAL_TEXT"
    IMAGE_ONLY_SUSPECTED = "IMAGE_ONLY_SUSPECTED"
    UNSUPPORTED_TEXT_ENCODING = "UNSUPPORTED_TEXT_ENCODING"
    PAGE_EXTRACTION_FAILED = "PAGE_EXTRACTION_FAILED"
    PAGE_LIMIT_REACHED = "PAGE_LIMIT_REACHED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class DocumentTarget:
    """Validated, session-scoped document reference resolved strictly inside approved roots."""

    document_id: str
    session_id: str
    root_id: str
    relative_path: str
    display_name: str
    document_type: DocumentType
    extension: str
    file_identity: FileObjectIdentity
    parent_identity: FileObjectIdentity
    size_bytes: int
    modified_at_utc: str
    created_at_utc: str | None
    selection_source: SelectionSource
    observed_at_utc: str
    expires_at_monotonic: float
    resolved_root_path: Path
    resolved_parent_path: Path
    resolved_target_path: Path

    def to_public_dict(self, *, include_full_path: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "document_id": self.document_id,
            "session_id": self.session_id,
            "root_id": self.root_id,
            "relative_path": self.relative_path,
            "display_name": self.display_name,
            "document_type": self.document_type.value,
            "extension": self.extension,
            "size_bytes": self.size_bytes,
            "modified_at_utc": self.modified_at_utc,
            "created_at_utc": self.created_at_utc,
            "selection_source": self.selection_source.value,
            "observed_at_utc": self.observed_at_utc,
            "identity": {
                "device_id": self.file_identity.device_id,
                "file_index": self.file_identity.file_index,
                "modified_ns": self.file_identity.modified_ns,
            },
        }
        if include_full_path:
            payload["resolved_path"] = str(self.resolved_target_path)
        return payload


@dataclass(frozen=True)
class DocumentMetadata:
    """Filesystem metadata & supported-capabilities view without full content parsing."""

    document_id: str
    root_id: str
    relative_path: str
    filename: str
    extension: str
    document_type: DocumentType
    size_bytes: int
    created_at_utc: str | None
    modified_at_utc: str
    capabilities: dict[str, bool]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["document_type"] = self.document_type.value
        return data


@dataclass(frozen=True)
class DocumentContext:
    """Session-local current document selection (no persistent document history)."""

    session_id: str
    selected_document_id: str
    root_id: str
    relative_path: str
    display_name: str
    selected_file_identity: FileObjectIdentity
    parent_identity: FileObjectIdentity
    document_type: DocumentType
    resolved_root_path: Path
    resolved_target_path: Path
    last_verified_page: int | None
    observed_page_count: int | None
    last_operation: str
    selected_at_utc: str
    expires_at_monotonic: float

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "selected_document_id": self.selected_document_id,
            "root_id": self.root_id,
            "relative_path": self.relative_path,
            "display_name": self.display_name,
            "document_type": self.document_type.value,
            "last_verified_page": self.last_verified_page,
            "observed_page_count": self.observed_page_count,
            "last_operation": self.last_operation,
            "selected_at_utc": self.selected_at_utc,
        }


@dataclass(frozen=True)
class ViewerResolution:
    """Approved Windows viewer or association resolution outcome."""

    approved: bool
    mode: str  # "explicit_viewer", "registered_association", "unavailable"
    app_id: str | None
    display_name: str
    executable_path: Path | None
    prog_id: str | None
    verification_status: str
    requires_shellexecute: bool = False
    error_code: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "approved": self.approved,
            "mode": self.mode,
            "app_id": self.app_id,
            "display_name": self.display_name,
            "executable_path": str(self.executable_path) if self.executable_path else None,
            "prog_id": self.prog_id,
            "verification_status": self.verification_status,
            "requires_shellexecute": self.requires_shellexecute,
            "error_code": self.error_code,
            "message": self.message,
        }


@dataclass(frozen=True)
class DocumentLaunchOutcome:
    """Observed document activation and window-verification report."""

    status: str  # OK, FAILED, CANCELLED
    outcome: DocumentOpenOutcome
    document_id: str
    root_id: str
    relative_path: str
    viewer_app_id: str | None
    viewer_display_name: str
    activation_accepted: bool
    process_observed: bool
    window_observed: bool
    document_identity_verified: bool
    spawned_pid: int | None
    verified_window_ids: tuple[int, ...] = ()
    side_effect_possible: bool = False
    error_code: str | None = None
    message: str = ""
    warnings: tuple[str, ...] = ()

    def to_observed_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "root_id": self.root_id,
            "relative_path": self.relative_path,
            "viewer_app_id": self.viewer_app_id,
            "viewer_display_name": self.viewer_display_name,
            "open_outcome": self.outcome.value,
            "activation_accepted": self.activation_accepted,
            "process_observed": self.process_observed,
            "window_observed": self.window_observed,
            "document_identity_verified": self.document_identity_verified,
            "spawned_pid": self.spawned_pid,
            "verified_window_ids": list(self.verified_window_ids),
            "side_effect_possible": self.side_effect_possible,
        }


@dataclass(frozen=True)
class PageTextResult:
    document_id: str
    page_number: int
    text: str
    character_count: int
    extraction_status: PageExtractionStatus
    truncated: bool
    warnings: tuple[str, ...]
    observed_at_utc: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "page_number": self.page_number,
            "text": self.text,
            "character_count": self.character_count,
            "extraction_status": self.extraction_status.value,
            "truncated": self.truncated,
            "warnings": list(self.warnings),
            "observed_at_utc": self.observed_at_utc,
        }


@dataclass(frozen=True)
class PdfMetadataResult:
    document_id: str
    page_count: int | None
    pdf_version: str | None
    encrypted: bool
    title: str | None
    author: str | None
    subject: str | None
    creator: str | None
    producer: str | None
    creation_date: str | None
    modification_date: str | None
    warnings: tuple[str, ...]
    snapshot_sha256: str
    source_matches_snapshot: bool
    worker_duration_ms: float
    resource_controls_active: bool
    content_trusted: bool = False  # Always False (document-provided metadata is untrusted)

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "page_count": self.page_count,
            "pdf_version": self.pdf_version,
            "encrypted": self.encrypted,
            "title": self.title,
            "author": self.author,
            "subject": self.subject,
            "creator": self.creator,
            "producer": self.producer,
            "creation_date": self.creation_date,
            "modification_date": self.modification_date,
            "warnings": list(self.warnings),
            "snapshot_sha256": self.snapshot_sha256,
            "source_matches_snapshot": self.source_matches_snapshot,
            "worker_duration_ms": self.worker_duration_ms,
            "resource_controls_active": self.resource_controls_active,
            "content_trusted": False,
        }


@dataclass(frozen=True)
class PdfExtractionResult:
    document_id: str
    page_count: int
    requested_pages: tuple[int, ...]
    processed_pages: tuple[int, ...]
    succeeded_pages: tuple[int, ...]
    failed_pages: tuple[int, ...]
    remaining_pages: tuple[int, ...]
    pages: tuple[PageTextResult, ...]
    complete: bool
    truncated: bool
    termination_reason: str | None
    warnings: tuple[str, ...]
    snapshot_sha256: str
    source_matches_snapshot: bool
    worker_duration_ms: float
    resource_controls_active: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "page_count": self.page_count,
            "requested_pages": list(self.requested_pages),
            "processed_pages": list(self.processed_pages),
            "succeeded_pages": list(self.succeeded_pages),
            "failed_pages": list(self.failed_pages),
            "remaining_pages": list(self.remaining_pages),
            "pages": [p.to_dict() for p in self.pages],
            "complete": self.complete,
            "truncated": self.truncated,
            "termination_reason": self.termination_reason,
            "warnings": list(self.warnings),
            "snapshot_sha256": self.snapshot_sha256,
            "source_matches_snapshot": self.source_matches_snapshot,
            "worker_duration_ms": self.worker_duration_ms,
            "resource_controls_active": self.resource_controls_active,
            "content_trusted": False,
        }


@dataclass(frozen=True)
class PdfSearchMatch:
    page_number: int
    matched_text: str
    snippet: str
    snippet_truncated: bool
    character_offset: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_number": self.page_number,
            "matched_text": self.matched_text,
            "snippet": self.snippet,
            "snippet_truncated": self.snippet_truncated,
            "character_offset": self.character_offset,
        }


@dataclass(frozen=True)
class PdfSearchResult:
    document_id: str
    page_count: int
    searched_pages: tuple[int, ...]
    remaining_pages: tuple[int, ...]
    matches: tuple[PdfSearchMatch, ...]
    total_returned: int
    match_limit_reached: bool
    search_complete: bool
    termination_reason: str | None
    warnings: tuple[str, ...]
    snapshot_sha256: str
    source_matches_snapshot: bool
    worker_duration_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "page_count": self.page_count,
            "searched_pages": list(self.searched_pages),
            "remaining_pages": list(self.remaining_pages),
            "matches": [m.to_dict() for m in self.matches],
            "total_returned": self.total_returned,
            "match_limit_reached": self.match_limit_reached,
            "search_complete": self.search_complete,
            "termination_reason": self.termination_reason,
            "warnings": list(self.warnings),
            "snapshot_sha256": self.snapshot_sha256,
            "source_matches_snapshot": self.source_matches_snapshot,
            "worker_duration_ms": self.worker_duration_ms,
            "content_trusted": False,
        }
