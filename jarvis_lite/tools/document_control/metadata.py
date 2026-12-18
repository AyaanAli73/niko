"""Basic filesystem document metadata extraction (never parses PDF contents or invents fields)."""

from __future__ import annotations

from jarvis_lite.config.schema import DocumentsConfig, FilesRootConfig
from jarvis_lite.tools.document_control.models import (
    DocumentMetadata,
    DocumentTarget,
    DocumentType,
)


def inspect_basic_document_metadata(
    target: DocumentTarget,
    *,
    root_config: FilesRootConfig,
    docs_config: DocumentsConfig,
    pdf_dependency_available: bool,
) -> DocumentMetadata:
    """Return observed OS file metadata & authorization-accurate capability flags."""
    can_open = bool(
        docs_config.enabled
        and root_config.allow_document_open
        and (
            (target.document_type == DocumentType.PDF and docs_config.allow_pdf_opening)
            or (target.document_type in {DocumentType.PLAIN_TEXT, DocumentType.MARKDOWN} and docs_config.allow_text_opening)
            or (target.document_type == DocumentType.SOURCE_CODE and docs_config.allow_source_editor_opening)
        )
    )
    is_pdf = target.document_type == DocumentType.PDF
    can_pdf_inspect = bool(
        is_pdf
        and docs_config.enabled
        and (root_config.allow_pdf_extract or root_config.allow_content_read)
        and pdf_dependency_available
    )
    can_pdf_extract = bool(
        can_pdf_inspect
        and docs_config.pdf.extraction_enabled
    )
    can_text_read = bool(
        target.document_type in {DocumentType.PLAIN_TEXT, DocumentType.MARKDOWN, DocumentType.SOURCE_CODE}
        and root_config.allow_content_read
    )
    return DocumentMetadata(
        document_id=target.document_id,
        root_id=target.root_id,
        relative_path=target.relative_path,
        filename=target.display_name,
        extension=target.extension,
        document_type=target.document_type,
        size_bytes=target.size_bytes,
        created_at_utc=target.created_at_utc,
        modified_at_utc=target.modified_at_utc,
        capabilities={
            "can_open_in_viewer": can_open,
            "can_read_plain_text": can_text_read,
            "can_inspect_pdf_metadata": can_pdf_inspect,
            "can_extract_pdf_text": can_pdf_extract,
            "can_search_pdf_text": can_pdf_extract,
            "can_edit": False,
        },
    )
