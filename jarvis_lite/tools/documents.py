"""Public facade (`documents`) for Phase 04 Part 4.4 document opening, metadata, and bounded PDF extraction."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.schema import DocumentsConfig, FilesConfig, PerformanceConfig
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.document_control.document_context import DocumentContextStore
from jarvis_lite.tools.document_control.document_launcher import SafeDocumentLauncher
from jarvis_lite.tools.document_control.eligibility import authorize_document_operation
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.metadata import inspect_basic_document_metadata
from jarvis_lite.tools.document_control.models import (
    DocumentLaunchOutcome,
    DocumentMetadata,
    DocumentOpenOutcome,
    DocumentTarget,
    DocumentType,
    PageExtractionStatus,
    PageTextResult,
    PdfExtractionResult,
    PdfMetadataResult,
    PdfSearchMatch,
    PdfSearchResult,
)
from jarvis_lite.tools.document_control.pdf.dependency import inspect_pdf_dependency
from jarvis_lite.tools.document_control.pdf.resource_limits import probe_job_object_support
from jarvis_lite.tools.document_control.pdf.worker_manager import PdfWorkerManager
from jarvis_lite.tools.document_control.target_resolver import DocumentTargetResolver
from jarvis_lite.tools.document_control.verification import verify_document_launch
from jarvis_lite.tools.document_control.viewer_registry import DocumentViewerRegistry
from jarvis_lite.tools.files import FileToolService

_DOC_LOGGER = logging.getLogger("jarvis_lite.documents")


class DocumentToolService:
    """Service-layer facade coordinating safe document opening, metadata, context, and isolated PDF workers."""

    def __init__(
        self,
        *,
        file_tool_service: FileToolService | None = None,
        config_manager: ConfigurationManager | None = None,
        files_config: FilesConfig | None = None,
        docs_config: DocumentsConfig | None = None,
        perf_config: PerformanceConfig | None = None,
        project_root: Path | None = None,
        known_folder_resolver: Any = None,
        home_dir: Path | None = None,
        session_id: str = "default",
        app_registry: ApplicationRegistry | None = None,
        viewer_registry: DocumentViewerRegistry | None = None,
        launcher: SafeDocumentLauncher | None = None,
        worker_manager: PdfWorkerManager | None = None,
        dependency_inspector: Callable[[], dict[str, Any]] | None = None,
        verify_launch_fn: Callable[..., DocumentLaunchOutcome] | None = None,
    ) -> None:
        self._project_root = (
            project_root
            or (getattr(config_manager, "_project_root", None) if config_manager is not None else None)
            or resolve_project_root()
        )
        if file_tool_service is not None:
            self._files = file_tool_service
            cfg_files = file_tool_service.search_service.config
        elif files_config is not None:
            cfg_files = files_config
            self._files = FileToolService(
                files_config=cfg_files,
                project_root=self._project_root,
                known_folder_resolver=known_folder_resolver,
                home_dir=home_dir,
                session_id=session_id,
            )
        else:
            mgr = config_manager or ConfigurationManager(project_root=self._project_root)
            if config_manager is None:
                mgr.load()
            cfg = mgr.get_config()
            cfg_files = cfg.files
            if docs_config is None:
                docs_config = cfg.documents
            if perf_config is None:
                perf_config = cfg.performance
            self._files = FileToolService(
                config_manager=mgr,
                files_config=cfg_files,
                project_root=self._project_root,
                known_folder_resolver=known_folder_resolver,
                home_dir=home_dir,
                session_id=session_id,
            )

        if docs_config is None or perf_config is None:
            mgr2 = config_manager or ConfigurationManager(project_root=self._project_root)
            if config_manager is None:
                mgr2.load()
            cfg2 = mgr2.get_config()
            if docs_config is None:
                docs_config = cfg2.documents
            if perf_config is None:
                perf_config = cfg2.performance

        self._files_cfg = cfg_files
        self._docs_cfg = docs_config
        self._perf_cfg = perf_config
        self._dep_fn = dependency_inspector or inspect_pdf_dependency
        self._context_store = DocumentContextStore(session_id=session_id, ttl_seconds=docs_config.context_ttl_seconds)
        self._resolver = DocumentTargetResolver(
            files_config=cfg_files,
            docs_config=docs_config,
            root_registry=self._files.search_service.root_registry,
            search_service=self._files.search_service,
            context_store=self._context_store,
            project_root=self._project_root,
        )
        self._viewers = viewer_registry or DocumentViewerRegistry(app_registry=app_registry)
        self._launcher = launcher or SafeDocumentLauncher()
        self._verify_launch = verify_launch_fn or verify_document_launch
        self._worker = worker_manager or PdfWorkerManager(
            pdf_config=docs_config.pdf,
            perf_config=perf_config,
            dependency_inspector=self._dep_fn,
        )

    @property
    def context_store(self) -> DocumentContextStore:
        return self._context_store

    @property
    def target_resolver(self) -> DocumentTargetResolver:
        return self._resolver

    @property
    def viewer_registry(self) -> DocumentViewerRegistry:
        return self._viewers

    @property
    def worker_manager(self) -> PdfWorkerManager:
        return self._worker

    def set_session_id(self, session_id: str) -> None:
        self._files.set_session_id(session_id)
        self._context_store.set_session_id(session_id)

    def _log_doc(
        self,
        *,
        op: str,
        doc_type: str,
        root: str,
        outcome: str,
        pages: int = 0,
        chars: int = 0,
        duration_ms: float = 0.0,
        error_code: str | None = None,
    ) -> None:
        _DOC_LOGGER.info(
            "operation=%s doc_type=%s root=%s outcome=%s pages=%s chars=%s duration_ms=%s error_code=%s",
            op,
            doc_type,
            root,
            outcome,
            pages,
            chars,
            duration_ms,
            error_code,
        )

    def open_document(
        self,
        *,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        file_id: str | None = None,
        document: str | None = None,
        viewer: str | None = None,
        dry_run: bool = False,
        cancel_token: threading.Event | None = None,
    ) -> DocumentLaunchOutcome | dict[str, Any]:
        target = self._resolver.resolve(
            operation="open",
            root=root,
            relative_path=relative_path,
            index=index,
            snapshot_id=snapshot_id,
            file_id=file_id,
            document=document,
        )
        v_res = self._viewers.resolve_viewer(
            doc_type=target.document_type,
            extension=target.extension,
            requested_viewer=viewer,
            docs_config=self._docs_cfg,
        )

        if dry_run:
            return {
                "dry_run": True,
                "outcome": DocumentOpenOutcome.DRY_RUN_COMPLETED.value,
                "document": target.to_public_dict(include_full_path=False),
                "viewer": v_res.to_dict(),
                "message": (
                    f"Dry-run: '{target.display_name}' validated inside '{target.root_id}' for "
                    f"{v_res.display_name}; no application launched."
                ),
            }

        t0 = time.monotonic()
        raw = self._launcher.launch(target=target, viewer=v_res, cancel_token=cancel_token)
        outcome = self._verify_launch(
            target=target,
            viewer=v_res,
            raw=raw,
            timeout_seconds=min(float(self._docs_cfg.open_timeout_seconds), 3.0),
            cancel_token=cancel_token,
        )
        if outcome.activation_accepted:
            self._context_store.update_from_target(target, operation="documents.open")

        self._log_doc(
            op="open",
            doc_type=target.document_type.value,
            root=target.root_id,
            outcome=outcome.outcome.value,
            duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
            error_code=outcome.error_code,
        )
        return outcome

    def get_metadata(
        self,
        *,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        file_id: str | None = None,
        document: str | None = None,
        dry_run: bool = False,
    ) -> DocumentMetadata | dict[str, Any]:
        target = self._resolver.resolve(
            operation="metadata",
            root=root,
            relative_path=relative_path,
            index=index,
            snapshot_id=snapshot_id,
            file_id=file_id,
            document=document,
        )
        if dry_run:
            return {
                "dry_run": True,
                "document": target.to_public_dict(include_full_path=False),
                "message": f"Dry-run: target '{target.display_name}' validated for basic metadata inspection.",
            }
        _, rcfg = authorize_document_operation(
            root_registry=self._files.search_service.root_registry,
            files_config=self._files_cfg,
            docs_config=self._docs_cfg,
            root_name=target.root_id,
            operation="metadata",
        )
        dep_ok = bool(self._dep_fn().get("available"))
        meta = inspect_basic_document_metadata(
            target,
            root_config=rcfg,
            docs_config=self._docs_cfg,
            pdf_dependency_available=dep_ok,
        )
        self._context_store.update_from_target(target, operation="documents.get_metadata")
        self._log_doc(
            op="get_metadata",
            doc_type=target.document_type.value,
            root=target.root_id,
            outcome="VERIFIED",
        )
        return meta

    def status(self) -> dict[str, Any]:
        cur = self._context_store.get_valid()
        dep = self._dep_fn()
        job_info = probe_job_object_support()
        return {
            "documents_enabled": self._docs_cfg.enabled,
            "pdf_extraction_enabled": self._docs_cfg.pdf.extraction_enabled,
            "pdf_dependency": dep,
            "worker_resource_controls": job_info,
            "limits": self._worker.limits.to_dict(),
            "has_active_context": cur is not None,
            "current_document": cur.to_public_dict() if cur else None,
        }

    def inspect_viewers(self) -> dict[str, Any]:
        if not self._docs_cfg.enabled:
            raise DocumentControlError("DOCUMENT_FEATURE_DISABLED", "Document operations are disabled ('[documents].enabled = false').")
        return self._viewers.list_available_viewers()

    def clear_context(self) -> dict[str, Any]:
        had = self._context_store.clear()
        return {"cleared": had, "has_active_context": False}

    def _require_pdf_target(
        self,
        *,
        operation: str,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        file_id: str | None = None,
        document: str | None = None,
    ) -> DocumentTarget:
        target = self._resolver.resolve(
            operation=operation,
            root=root,
            relative_path=relative_path,
            index=index,
            snapshot_id=snapshot_id,
            file_id=file_id,
            document=document,
        )
        if target.document_type != DocumentType.PDF:
            raise DocumentControlError(
                "DOCUMENT_TYPE_UNSUPPORTED",
                f"Target '{target.display_name}' ({target.extension}) is not a PDF document.",
            )
        return target

    def pdf_metadata(
        self,
        *,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        file_id: str | None = None,
        document: str | None = None,
        dry_run: bool = False,
        cancel_token: threading.Event | None = None,
    ) -> PdfMetadataResult | dict[str, Any]:
        target = self._require_pdf_target(
            operation="pdf_inspect",
            root=root,
            relative_path=relative_path,
            index=index,
            snapshot_id=snapshot_id,
            file_id=file_id,
            document=document,
        )
        if dry_run:
            return {
                "dry_run": True,
                "document": target.to_public_dict(),
                "pdf_dependency": self._dep_fn(),
                "limits": self._worker.limits.to_dict(),
                "message": f"Dry-run: '{target.display_name}' eligible for PDF metadata inspection; worker not started.",
            }

        data, snap, src_ok, dur_ms, ctrl_ok = self._worker.execute_operation(
            target=target,
            operation="metadata",
            cancel_token=cancel_token,
        )
        pcnt = data.get("page_count")
        self._context_store.update_from_target(
            target,
            operation="documents.pdf.metadata",
            observed_page_count=int(pcnt) if isinstance(pcnt, int) else None,
        )
        self._log_doc(
            op="pdf_metadata",
            doc_type="PDF",
            root=target.root_id,
            outcome="VERIFIED",
            pages=int(pcnt) if isinstance(pcnt, int) else 0,
            duration_ms=dur_ms,
        )
        return PdfMetadataResult(
            document_id=target.document_id,
            page_count=pcnt,
            pdf_version=data.get("pdf_version"),
            encrypted=bool(data.get("encrypted", False)),
            title=data.get("title"),
            author=data.get("author"),
            subject=data.get("subject"),
            creator=data.get("creator"),
            producer=data.get("producer"),
            creation_date=data.get("creation_date"),
            modification_date=data.get("modification_date"),
            warnings=tuple(str(w) for w in (data.get("warnings") or ())),
            snapshot_sha256=snap.content_sha256,
            source_matches_snapshot=src_ok,
            worker_duration_ms=dur_ms,
            resource_controls_active=ctrl_ok,
        )

    def pdf_page_count(
        self,
        *,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        file_id: str | None = None,
        document: str | None = None,
        dry_run: bool = False,
        cancel_token: threading.Event | None = None,
    ) -> dict[str, Any]:
        target = self._require_pdf_target(
            operation="pdf_inspect",
            root=root,
            relative_path=relative_path,
            index=index,
            snapshot_id=snapshot_id,
            file_id=file_id,
            document=document,
        )
        if dry_run:
            return {
                "dry_run": True,
                "document": target.to_public_dict(),
                "pdf_dependency": self._dep_fn(),
                "message": f"Dry-run: '{target.display_name}' eligible for PDF page count; worker not started.",
            }
        data, snap, src_ok, dur_ms, ctrl_ok = self._worker.execute_operation(
            target=target,
            operation="page_count",
            cancel_token=cancel_token,
        )
        pcnt = int(data["page_count"])
        self._context_store.update_from_target(
            target,
            operation="documents.pdf.page_count",
            observed_page_count=pcnt,
        )
        self._log_doc(
            op="pdf_page_count",
            doc_type="PDF",
            root=target.root_id,
            outcome="VERIFIED",
            pages=pcnt,
            duration_ms=dur_ms,
        )
        return {
            "document_id": target.document_id,
            "root_id": target.root_id,
            "relative_path": target.relative_path,
            "page_count": pcnt,
            "encrypted": bool(data.get("encrypted", False)),
            "pdf_version": data.get("pdf_version"),
            "snapshot_sha256": snap.content_sha256,
            "source_matches_snapshot": src_ok,
            "worker_duration_ms": dur_ms,
            "resource_controls_active": ctrl_ok,
        }

    def pdf_extract_text(
        self,
        *,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        file_id: str | None = None,
        document: str | None = None,
        page: int | None = None,
        start_page: int | None = None,
        end_page: int | None = None,
        max_characters: int | None = None,
        dry_run: bool = False,
        cancel_token: threading.Event | None = None,
    ) -> PdfExtractionResult | dict[str, Any]:
        target = self._require_pdf_target(
            operation="pdf_extract",
            root=root,
            relative_path=relative_path,
            index=index,
            snapshot_id=snapshot_id,
            file_id=file_id,
            document=document,
        )
        from jarvis_lite.tools.document_control.pdf.page_ranges import resolve_requested_pages

        eff = self._worker.limits
        # Pre-validate syntax of page arguments before worker launch
        resolve_requested_pages(
            page=page,
            start_page=start_page,
            end_page=end_page,
            total_pages=None,
            default_pages=eff.default_extract_pages,
            max_pages_per_request=eff.max_pages_per_request,
            max_document_pages=eff.max_document_pages,
        )
        if dry_run:
            return {
                "dry_run": True,
                "document": target.to_public_dict(),
                "pdf_dependency": self._dep_fn(),
                "limits": eff.to_dict(),
                "range_validation": "Page range syntax valid; exact page bounds await parser check.",
                "message": f"Dry-run: '{target.display_name}' validated for PDF text extraction; worker not started.",
            }

        data, snap, src_ok, dur_ms, ctrl_ok = self._worker.execute_operation(
            target=target,
            operation="extract_text",
            arguments={
                "page": page,
                "start_page": start_page,
                "end_page": end_page,
                "max_characters": max_characters,
            },
            cancel_token=cancel_token,
        )
        pages_typed = tuple(
            PageTextResult(
                document_id=target.document_id,
                page_number=int(p["page_number"]),
                text=str(p["text"]),
                character_count=int(p["character_count"]),
                extraction_status=PageExtractionStatus(p["extraction_status"]),
                truncated=bool(p["truncated"]),
                warnings=tuple(str(w) for w in (p.get("warnings") or ())),
                observed_at_utc=str(p["observed_at_utc"]),
            )
            for p in (data.get("pages") or ())
        )
        last_pg = pages_typed[-1].page_number if pages_typed else None
        self._context_store.update_from_target(
            target,
            operation="documents.pdf.extract_text",
            last_verified_page=last_pg,
            observed_page_count=int(data["page_count"]),
        )
        tot_chars = sum(p.character_count for p in pages_typed)
        self._log_doc(
            op="pdf_extract_text",
            doc_type="PDF",
            root=target.root_id,
            outcome="VERIFIED" if data.get("complete") else "PARTIAL",
            pages=len(pages_typed),
            chars=tot_chars,
            duration_ms=dur_ms,
        )
        return PdfExtractionResult(
            document_id=target.document_id,
            page_count=int(data["page_count"]),
            requested_pages=tuple(int(x) for x in data["requested_pages"]),
            processed_pages=tuple(int(x) for x in data["processed_pages"]),
            succeeded_pages=tuple(int(x) for x in data["succeeded_pages"]),
            failed_pages=tuple(int(x) for x in data["failed_pages"]),
            remaining_pages=tuple(int(x) for x in data["remaining_pages"]),
            pages=pages_typed,
            complete=bool(data["complete"]),
            truncated=bool(data["truncated"]),
            termination_reason=data.get("termination_reason"),
            warnings=tuple(str(w) for w in (data.get("warnings") or ())),
            snapshot_sha256=snap.content_sha256,
            source_matches_snapshot=src_ok,
            worker_duration_ms=dur_ms,
            resource_controls_active=ctrl_ok,
        )

    def pdf_search(
        self,
        *,
        query: str,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        file_id: str | None = None,
        document: str | None = None,
        start_page: int | None = None,
        end_page: int | None = None,
        case_sensitive: bool = False,
        whole_word: bool = False,
        match_limit: int | None = None,
        dry_run: bool = False,
        cancel_token: threading.Event | None = None,
    ) -> PdfSearchResult | dict[str, Any]:
        target = self._require_pdf_target(
            operation="pdf_search",
            root=root,
            relative_path=relative_path,
            index=index,
            snapshot_id=snapshot_id,
            file_id=file_id,
            document=document,
        )
        if not query or not str(query).strip():
            raise DocumentControlError("SEARCH_QUERY_MISSING", "Search query cannot be empty.")
        if len(str(query).strip()) > 256:
            raise DocumentControlError("SEARCH_QUERY_TOO_LONG", "Search query exceeds 256 characters.")
        if dry_run:
            return {
                "dry_run": True,
                "document": target.to_public_dict(),
                "pdf_dependency": self._dep_fn(),
                "message": f"Dry-run: '{target.display_name}' validated for PDF text search; worker not started.",
            }

        data, snap, src_ok, dur_ms, _ = self._worker.execute_operation(
            target=target,
            operation="search_text",
            arguments={
                "query": str(query).strip(),
                "start_page": start_page,
                "end_page": end_page,
                "case_sensitive": case_sensitive,
                "whole_word": whole_word,
                "match_limit": match_limit,
            },
            cancel_token=cancel_token,
        )
        matches_typed = tuple(
            PdfSearchMatch(
                page_number=int(m["page_number"]),
                matched_text=str(m["matched_text"]),
                snippet=str(m["snippet"]),
                snippet_truncated=bool(m["snippet_truncated"]),
                character_offset=m.get("character_offset"),
            )
            for m in (data.get("matches") or ())
        )
        self._context_store.update_from_target(
            target,
            operation="documents.pdf.search",
            observed_page_count=int(data["page_count"]),
        )
        self._log_doc(
            op="pdf_search",
            doc_type="PDF",
            root=target.root_id,
            outcome="VERIFIED" if data.get("search_complete") else "PARTIAL",
            pages=len(data.get("searched_pages") or ()),
            chars=len(matches_typed),
            duration_ms=dur_ms,
        )
        return PdfSearchResult(
            document_id=target.document_id,
            page_count=int(data["page_count"]),
            searched_pages=tuple(int(x) for x in data["searched_pages"]),
            remaining_pages=tuple(int(x) for x in data["remaining_pages"]),
            matches=matches_typed,
            total_returned=int(data["total_returned"]),
            match_limit_reached=bool(data["match_limit_reached"]),
            search_complete=bool(data["search_complete"]),
            termination_reason=data.get("termination_reason"),
            warnings=tuple(str(w) for w in (data.get("warnings") or ())),
            snapshot_sha256=snap.content_sha256,
            source_matches_snapshot=src_ok,
            worker_duration_ms=dur_ms,
        )


def open_document(**kwargs: Any) -> Any:
    return DocumentToolService().open_document(**kwargs)


def get_metadata(**kwargs: Any) -> Any:
    return DocumentToolService().get_metadata(**kwargs)


def pdf_metadata(**kwargs: Any) -> Any:
    return DocumentToolService().pdf_metadata(**kwargs)


def pdf_page_count(**kwargs: Any) -> Any:
    return DocumentToolService().pdf_page_count(**kwargs)


def pdf_extract_text(**kwargs: Any) -> Any:
    return DocumentToolService().pdf_extract_text(**kwargs)


def pdf_search(**kwargs: Any) -> Any:
    return DocumentToolService().pdf_search(**kwargs)
