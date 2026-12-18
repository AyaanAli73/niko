"""Canonical ToolRegistry handler adapters for Phase 04 Part 4.4 documents.* tools."""

from __future__ import annotations

from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    ToolRequest,
    VerificationEvidence,
)
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import (
    DocumentLaunchOutcome,
    DocumentMetadata,
    DocumentOpenOutcome,
    PdfExtractionResult,
    PdfMetadataResult,
    PdfSearchResult,
)
from jarvis_lite.tools.documents import DocumentToolService
from jarvis_lite.tools.file_control.tool_handlers import _files_service


def _documents_service(ctx: Any) -> DocumentToolService:
    svc = ctx.services.get("documents")
    if isinstance(svc, DocumentToolService):
        if getattr(ctx, "session_id", None):
            svc.set_session_id(str(ctx.session_id))
        return svc

    files_svc = _files_service(ctx)
    mgr = ctx.services.get("config_manager")
    docs_cfg = None
    perf_cfg = None
    if mgr is not None and hasattr(mgr, "get_config"):
        cfg = mgr.get_config()
        docs_cfg = cfg.documents
        perf_cfg = cfg.performance
    elif getattr(ctx, "config_snapshot", None) is not None:
        docs_cfg = ctx.config_snapshot.config.documents
        perf_cfg = ctx.config_snapshot.config.performance

    sess_id = str(getattr(ctx, "session_id", None) or "default")
    svc = DocumentToolService(
        file_tool_service=files_svc,
        config_manager=mgr if isinstance(mgr, ConfigurationManager) else None,
        docs_config=docs_cfg,
        perf_config=perf_cfg,
        session_id=sess_id,
    )
    ctx.services["documents"] = svc
    return svc


def _map_doc_error_outcome(code: str) -> tuple[ActionResultStatus, ActionOutcome]:
    if code in {"DOCUMENT_FEATURE_DISABLED", "PDF_EXTRACTION_DISABLED"}:
        return ActionResultStatus.FAILED, ActionOutcome.FEATURE_DISABLED
    if code in {
        "DOCUMENT_ACCESS_DENIED",
        "DOCUMENT_OPEN_PERMISSION_DENIED",
        "DOCUMENT_CONTENT_PERMISSION_DENIED",
        "PROTECTED_PATH",
        "PATH_OUTSIDE_APPROVED_ROOT",
        "REPARSE_POINT_REJECTED",
    }:
        return ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED
    if code in {"DOCUMENT_NOT_FOUND", "DOCUMENT_CONTEXT_NOT_FOUND", "VIEWER_NOT_AVAILABLE"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_NOT_FOUND
    if code == "DOCUMENT_AMBIGUOUS":
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_AMBIGUOUS
    if code in {"DOCUMENT_REFERENCE_STALE", "DOCUMENT_CHANGED_SINCE_READ"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_CHANGED
    if code in {"DOCUMENT_TYPE_UNSUPPORTED", "PDF_DEPENDENCY_UNAVAILABLE", "PDF_ENCRYPTED", "NO_EXTRACTABLE_TEXT"}:
        return ActionResultStatus.FAILED, ActionOutcome.UNSUPPORTED
    if code in {"PAGE_OUT_OF_RANGE", "INVALID_PAGE_RANGE", "SEARCH_QUERY_MISSING", "SEARCH_QUERY_TOO_LONG", "PDF_TOO_LARGE"}:
        return ActionResultStatus.FAILED, ActionOutcome.INVALID_ARGUMENT
    if code == "PDF_PROCESSING_TIMEOUT":
        return ActionResultStatus.FAILED, ActionOutcome.TIMEOUT
    if code == "CANCELLED":
        return ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED
    return ActionResultStatus.FAILED, ActionOutcome.FAILED


def _doc_error_result(req: ToolRequest, exc: DocumentControlError, method: str) -> ActionResult:
    st, out = _map_doc_error_outcome(exc.error_code)
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=st,
        outcome=out,
        safe_message=exc.message,
        error_code=exc.error_code,
        observed_state={"error_details": exc.details, "remediation": exc.remediation},
        side_effect_possible=exc.side_effect_possible,
        verification={"method": method, "verified": False},
    )


def handle_documents_open(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _documents_service(ctx)
    args = req.arguments
    try:
        res = svc.open_document(
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            file_id=args.get("file_id"),
            document=args.get("document"),
            viewer=args.get("viewer"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        if isinstance(res, dict):
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.DRY_RUN_COMPLETED,
                safe_message=res["message"],
                observed_state=res,
                side_effect_possible=False,
                verification={"method": "DOCUMENT_ACTIVATION_DRY_RUN", "verified": False},
            )
        assert isinstance(res, DocumentLaunchOutcome)
        obs = res.to_observed_dict()
        if res.status == "CANCELLED":
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.CANCELLED,
                outcome=ActionOutcome.CANCELLED,
                safe_message=res.message,
                observed_state=obs,
                error_code="CANCELLED",
                side_effect_possible=res.side_effect_possible,
                verification={"method": "WINDOWS_DOCUMENT_ACTIVATION", "verified": False},
            )
        if res.status == "FAILED":
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.FAILED,
                safe_message=res.message,
                observed_state=obs,
                error_code=res.error_code or "DOCUMENT_OPEN_FAILED",
                side_effect_possible=res.side_effect_possible,
                verification={"method": "WINDOWS_DOCUMENT_ACTIVATION", "verified": False},
            )
        is_verified = res.outcome == DocumentOpenOutcome.DOCUMENT_OPEN_VERIFIED
        out_enum = ActionOutcome.VERIFIED if is_verified else ActionOutcome.INPUT_SUBMITTED
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=out_enum,
            safe_message=res.message,
            observed_state=obs,
            side_effect_possible=True,
            verification={"method": "WINDOWS_DOCUMENT_ACTIVATION", "verified": is_verified},
            evidence=(
                VerificationEvidence(
                    verification_method="WINDOWS_DOCUMENT_ACTIVATION",
                    required_postcondition=f"Activate approved viewer for {res.relative_path}",
                    observed_postcondition=f"outcome={res.outcome.value}, viewer={res.viewer_display_name}, pid={res.spawned_pid}",
                    verified=is_verified,
                ),
            ),
        )
    except DocumentControlError as exc:
        return _doc_error_result(req, exc, "WINDOWS_DOCUMENT_ACTIVATION")


def handle_documents_get_metadata(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _documents_service(ctx)
    args = req.arguments
    try:
        res = svc.get_metadata(
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            file_id=args.get("file_id"),
            document=args.get("document"),
            dry_run=req.dry_run,
        )
        if isinstance(res, dict):
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.DRY_RUN_COMPLETED,
                safe_message=res["message"],
                observed_state=res,
                side_effect_possible=False,
                verification={"method": "DOCUMENT_METADATA_OBSERVATION", "verified": False},
            )
        assert isinstance(res, DocumentMetadata)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Metadata for {res.document_type.value} '{res.filename}' ({res.size_bytes} bytes).",
            observed_state={"metadata": res.to_dict()},
            side_effect_possible=False,
            verification={"method": "DOCUMENT_METADATA_OBSERVATION", "verified": True},
        )
    except DocumentControlError as exc:
        return _doc_error_result(req, exc, "DOCUMENT_METADATA_OBSERVATION")


def handle_documents_status(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _documents_service(ctx)
    data = svc.status()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=(
            f"Current document: {data['current_document']['display_name']} ({data['current_document']['root_id']})."
            if data["has_active_context"]
            else "No active document selected in the current session."
        ),
        observed_state=data,
        side_effect_possible=False,
        verification={"method": "DOCUMENT_CONTEXT_OBSERVATION", "verified": True},
    )


def handle_documents_inspect_viewers(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _documents_service(ctx)
    try:
        data = svc.inspect_viewers()
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Found {len(data['pdf_viewers'])} approved PDF viewer(s) and {len(data['text_editors'])} editor(s).",
            observed_state=data,
            side_effect_possible=False,
            verification={"method": "VIEWER_DISCOVERY", "verified": True},
        )
    except DocumentControlError as exc:
        return _doc_error_result(req, exc, "VIEWER_DISCOVERY")


def handle_documents_clear_context(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _documents_service(ctx)
    data = svc.clear_context()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message="Cleared active session document context.",
        observed_state=data,
        side_effect_possible=False,
        verification={"method": "DOCUMENT_CONTEXT_OBSERVATION", "verified": True},
    )


def handle_documents_pdf_metadata(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _documents_service(ctx)
    args = req.arguments
    try:
        res = svc.pdf_metadata(
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            file_id=args.get("file_id"),
            document=args.get("document"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        if isinstance(res, dict):
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.DRY_RUN_COMPLETED,
                safe_message=res["message"],
                observed_state=res,
                side_effect_possible=False,
                verification={"method": "BOUNDED_LOCAL_PDF_PARSER", "verified": False},
            )
        assert isinstance(res, PdfMetadataResult)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"PDF metadata extracted ({res.page_count} pages, encrypted={res.encrypted}).",
            observed_state={"pdf_metadata": res.to_dict()},
            warnings=list(res.warnings),
            side_effect_possible=False,
            verification={"method": "BOUNDED_LOCAL_PDF_PARSER", "verified": True},
        )
    except DocumentControlError as exc:
        return _doc_error_result(req, exc, "BOUNDED_LOCAL_PDF_PARSER")


def handle_documents_pdf_page_count(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _documents_service(ctx)
    args = req.arguments
    try:
        res = svc.pdf_page_count(
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            file_id=args.get("file_id"),
            document=args.get("document"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        if res.get("dry_run"):
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.DRY_RUN_COMPLETED,
                safe_message=res["message"],
                observed_state=res,
                side_effect_possible=False,
                verification={"method": "BOUNDED_LOCAL_PDF_PARSER", "verified": False},
            )
        cnt = int(res["page_count"])
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Sir, is PDF mein {cnt} pages hain.",
            observed_state=res,
            side_effect_possible=False,
            verification={"method": "BOUNDED_LOCAL_PDF_PARSER", "verified": True},
        )
    except DocumentControlError as exc:
        return _doc_error_result(req, exc, "BOUNDED_LOCAL_PDF_PARSER")


def handle_documents_pdf_extract_text(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _documents_service(ctx)
    args = req.arguments
    try:
        res = svc.pdf_extract_text(
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            file_id=args.get("file_id"),
            document=args.get("document"),
            page=args.get("page"),
            start_page=args.get("start_page"),
            end_page=args.get("end_page"),
            max_characters=args.get("max_characters"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        if isinstance(res, dict):
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.DRY_RUN_COMPLETED,
                safe_message=res["message"],
                observed_state=res,
                side_effect_possible=False,
                verification={"method": "BOUNDED_LOCAL_PDF_PARSER", "verified": False},
            )
        assert isinstance(res, PdfExtractionResult)
        if not res.complete:
            out_e = ActionOutcome.PARTIALLY_EXECUTED
            msg = f"Extracted {len(res.succeeded_pages)} of {len(res.requested_pages)} requested page(s)."
        else:
            out_e = ActionOutcome.VERIFIED
            msg = (
                f"Sir, ye page {', '.join(str(p) for p in res.succeeded_pages)} se locally extract kiya gaya text hai."
                if len(res.succeeded_pages) <= 3
                else f"Extracted text from {len(res.succeeded_pages)} pages."
            )
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=out_e,
            safe_message=msg,
            observed_state=res.to_dict(),
            warnings=list(res.warnings),
            error_code=res.termination_reason,
            side_effect_possible=False,
            verification={"method": "BOUNDED_LOCAL_PDF_PARSER", "verified": True},
        )
    except DocumentControlError as exc:
        return _doc_error_result(req, exc, "BOUNDED_LOCAL_PDF_PARSER")


def handle_documents_pdf_search(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _documents_service(ctx)
    args = req.arguments
    try:
        res = svc.pdf_search(
            query=str(args["query"]),
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            file_id=args.get("file_id"),
            document=args.get("document"),
            start_page=args.get("start_page"),
            end_page=args.get("end_page"),
            case_sensitive=bool(args.get("case_sensitive", False)),
            whole_word=bool(args.get("whole_word", False)),
            match_limit=args.get("match_limit"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        if isinstance(res, dict):
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.DRY_RUN_COMPLETED,
                safe_message=res["message"],
                observed_state=res,
                side_effect_possible=False,
                verification={"method": "BOUNDED_LOCAL_PDF_SEARCH", "verified": False},
            )
        assert isinstance(res, PdfSearchResult)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED if res.search_complete else ActionOutcome.PARTIALLY_EXECUTED,
            safe_message=f"Found {res.total_returned} match(es) across {len(res.searched_pages)} page(s).",
            observed_state=res.to_dict(),
            warnings=list(res.warnings),
            error_code=res.termination_reason,
            side_effect_possible=False,
            verification={"method": "BOUNDED_LOCAL_PDF_SEARCH", "verified": True},
        )
    except DocumentControlError as exc:
        return _doc_error_result(req, exc, "BOUNDED_LOCAL_PDF_SEARCH")
