"""Approved-root validation, per-root operation permissions, and reparse/protected guards."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.config.schema import DocumentsConfig, FilesConfig, FilesRootConfig
from jarvis_lite.tools.document_control.document_types import classify_document_extension
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import DocumentType
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import ApprovedRoot, RootApprovalState
from jarvis_lite.tools.file_control.mutations.models import FileObjectIdentity
from jarvis_lite.tools.file_control.path_validator import (
    is_remote_or_unc_path,
    is_within_root,
    validate_approved_subpath,
)
from jarvis_lite.tools.file_control.protected_paths import is_protected_path
from jarvis_lite.tools.file_control.reparse_guard import has_reparse_ancestor, inspect_stat_safety
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry


@dataclass(frozen=True)
class EligibleDocumentFile:
    root: ApprovedRoot
    root_config: FilesRootConfig
    root_abs: Path
    parent_abs: Path
    target_abs: Path
    relative_path: str
    document_type: DocumentType
    extension: str
    file_identity: FileObjectIdentity
    parent_identity: FileObjectIdentity
    size_bytes: int
    modified_ns: int | None
    created_ns: int | None


def authorize_document_operation(
    *,
    root_registry: ApprovedRootRegistry,
    files_config: FilesConfig,
    docs_config: DocumentsConfig,
    root_name: str,
    operation: str,  # "open", "metadata", "pdf_inspect", "pdf_extract", "pdf_search"
) -> tuple[ApprovedRoot, FilesRootConfig]:
    """Enforce separated per-root permissions across discovery, opening, metadata, and PDF extraction."""
    if not docs_config.enabled:
        raise DocumentControlError(
            "DOCUMENT_FEATURE_DISABLED",
            "Document operations are disabled in configuration ('[documents].enabled = false').",
        )
    if operation in {"pdf_extract", "pdf_search"} and not docs_config.pdf.extraction_enabled:
        raise DocumentControlError(
            "PDF_EXTRACTION_DISABLED",
            "Local PDF text extraction is disabled ('[documents.pdf].extraction_enabled = false').",
        )

    try:
        roots = root_registry.resolve_requested_roots(root_name)
    except FileControlError as exc:
        den = (
            "DOCUMENT_OPEN_PERMISSION_DENIED"
            if operation == "open"
            else ("DOCUMENT_CONTENT_PERMISSION_DENIED" if operation in {"pdf_extract", "pdf_search"} else "DOCUMENT_ACCESS_DENIED")
        )
        if exc.error_code in {"ROOT_NOT_APPROVED", "ROOT_APPROVAL_REQUIRED"}:
            raise DocumentControlError(den, exc.message, remediation=exc.remediation) from exc
        if exc.error_code in {"ROOT_INVALID", "PROTECTED_PATH_BLOCKED"}:
            raise DocumentControlError("PROTECTED_PATH", exc.message) from exc
        raise DocumentControlError("PATH_OUTSIDE_APPROVED_ROOT", exc.message) from exc

    if len(roots) != 1 or roots[0].resolved_path is None:
        raise DocumentControlError("PATH_OUTSIDE_APPROVED_ROOT", "Specify a single valid approved root.")
    root = roots[0]
    if root.approval_state != RootApprovalState.APPROVED or not root.is_searchable:
        raise DocumentControlError("DOCUMENT_ACCESS_DENIED", f"Root '{root.root_id}' is not approved.")
    if root.is_remote_or_unc and not docs_config.allow_remote_documents:
        raise DocumentControlError("PATH_OUTSIDE_APPROVED_ROOT", "Remote or UNC documents are blocked.")

    rcfg = files_config.roots.get(root.root_id)
    if rcfg is None or not rcfg.approved:
        raise DocumentControlError("DOCUMENT_ACCESS_DENIED", f"Root '{root.root_id}' is unapproved.")

    # Separate permission checks!
    if operation == "open":
        if not rcfg.allow_document_open:
            raise DocumentControlError(
                "DOCUMENT_OPEN_PERMISSION_DENIED",
                f"Root '{root.root_id}' lacks '[files.roots.{root.root_id}].allow_document_open = true'.",
                remediation=f"Enable allow_document_open = true on [files.roots.{root.root_id}] to open documents.",
            )
    elif operation in {"pdf_extract", "pdf_search"}:
        if not (rcfg.allow_pdf_extract or rcfg.allow_content_read):
            raise DocumentControlError(
                "DOCUMENT_CONTENT_PERMISSION_DENIED",
                f"Root '{root.root_id}' lacks PDF extraction permission ('allow_pdf_extract = true' or 'allow_content_read = true').",
                remediation=f"Set allow_pdf_extract = true on [files.roots.{root.root_id}].",
            )
    elif operation == "pdf_inspect":
        # Inspecting PDF metadata/page count also requires explicit content/pdf read or inspect authorization?
        # Wait: Section 13: "Metadata inspection does not authorize full-document reading",
        # "Filename search does not authorize content extraction."
        # Root approval authorizes basic metadata; pdf_inspect requires allow_pdf_extract OR allow_content_read OR allow_document_open?
        # Even tighter: require allow_pdf_extract OR allow_content_read (unless basic metadata)!
        if not (rcfg.allow_pdf_extract or rcfg.allow_content_read):
            raise DocumentControlError(
                "DOCUMENT_CONTENT_PERMISSION_DENIED",
                f"Root '{root.root_id}' lacks PDF inspection permission ('allow_pdf_extract' or 'allow_content_read').",
                remediation=f"Set allow_pdf_extract = true on [files.roots.{root.root_id}].",
            )

    return root, rcfg


def validate_document_file(
    *,
    root: ApprovedRoot,
    root_config: FilesRootConfig,
    relative_path: str,
    operation: str,
    files_config: FilesConfig,
    docs_config: DocumentsConfig,
    project_root: Path | None = None,
) -> EligibleDocumentFile:
    """Validate containment, reparse/protected/cloud safety, ordinary file, and allowed document type."""
    assert root.resolved_path is not None
    root_abs = Path(os.path.abspath(str(root.resolved_path)))
    if (is_remote_or_unc_path(root_abs) and not docs_config.allow_remote_documents) or has_reparse_ancestor(root_abs)[0]:
        raise DocumentControlError("REPARSE_POINT_REJECTED", "Approved root failed local/reparse safety check.")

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
        raise DocumentControlError(code_map.get(exc.error_code, "PATH_OUTSIDE_APPROVED_ROOT"), exc.message) from exc

    if not is_within_root(target_abs, root_abs):
        raise DocumentControlError("PATH_OUTSIDE_APPROVED_ROOT", "Document path lies outside approved root.")

    prot, p_reason = is_protected_path(target_abs, project_root=project_root, root_path=root_abs)
    if prot:
        raise DocumentControlError("PROTECTED_PATH", p_reason or "Document path is protected.")

    doc_type, ext = classify_document_extension(
        target_abs.name,
        docs_config=docs_config,
        for_opening=(operation == "open"),
    )

    if not os.path.lexists(target_abs):
        raise DocumentControlError("DOCUMENT_NOT_FOUND", f"Document '{relative_path}' was not found.")

    try:
        st = os.lstat(target_abs)
        par_st = os.lstat(target_abs.parent)
    except OSError as exc:
        raise DocumentControlError("DOCUMENT_ACCESS_DENIED", f"Cannot inspect document: {type(exc).__name__}") from exc

    safety = inspect_stat_safety(st, exists=True)
    if safety.is_reparse_or_symlink or safety.is_cloud_placeholder:
        raise DocumentControlError(
            "REPARSE_POINT_REJECTED",
            "Symbolic links, junctions, and offline cloud placeholders are blocked for document operations.",
        )
    if not stat.S_ISREG(st.st_mode):
        raise DocumentControlError("DOCUMENT_TYPE_UNSUPPORTED", f"Target '{target_abs.name}' is not a regular file.")

    file_ident = FileObjectIdentity.from_stat(st, entry_type="file", is_reparse_or_symlink=False)
    par_ident = FileObjectIdentity.from_stat(par_st, entry_type="directory", is_reparse_or_symlink=False)
    rel_clean = os.path.relpath(str(target_abs), str(root_abs))
    created_ns = getattr(st, "st_birthtime_ns", None)
    return EligibleDocumentFile(
        root=root,
        root_config=root_config,
        root_abs=root_abs,
        parent_abs=target_abs.parent,
        target_abs=target_abs,
        relative_path=rel_clean,
        document_type=doc_type,
        extension=ext,
        file_identity=file_ident,
        parent_identity=par_ident,
        size_bytes=int(st.st_size),
        modified_ns=getattr(st, "st_mtime_ns", None),
        created_ns=created_ns,
    )
