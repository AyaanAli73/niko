"""Canonical ToolRegistry handler adapters for Phase 04 Part 4.1 scoped file search tools."""

from __future__ import annotations

from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    ToolRequest,
    VerificationEvidence,
)
from jarvis_lite.tools.file_control.editing.editing_service import TextEditExecutionResult
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import TextEditOutcome, TextReadResult
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import FileSearchMatch, FileSearchSummary
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import MutationOutcome
from jarvis_lite.tools.file_control.mutations.mutation_service import MutationExecutionResult
from jarvis_lite.tools.files import FileToolService
from jarvis_lite.tools.text import TextToolService
from jarvis_lite.tools.text_control.models import GuiTextOutcome, GuiTypingResult


def _files_service(ctx: Any) -> FileToolService:
    svc = ctx.services.get("files")
    if isinstance(svc, FileToolService):
        if getattr(ctx, "session_id", None):
            svc.set_session_id(str(ctx.session_id))
        return svc

    mgr = ctx.services.get("config_manager")
    files_cfg = None
    project_root = getattr(mgr, "_project_root", None) if mgr is not None else None
    if mgr is not None and hasattr(mgr, "get_config"):
        files_cfg = mgr.get_config().files
    elif getattr(ctx, "config_snapshot", None) is not None:
        files_cfg = ctx.config_snapshot.config.files

    resolver = ctx.services.get("known_folder_resolver")
    home_dir = ctx.services.get("files_home_dir")
    sess_id = str(getattr(ctx, "session_id", None) or "default")
    conf = ctx.services.get("confirmation_coordinator")
    if not isinstance(conf, ToolConfirmationCoordinator):
        conf = ToolConfirmationCoordinator(ttl_seconds=60.0)
        ctx.services["confirmation_coordinator"] = conf

    svc = FileToolService(
        config_manager=mgr if isinstance(mgr, ConfigurationManager) else None,
        files_config=files_cfg,
        project_root=project_root,
        known_folder_resolver=resolver,
        home_dir=home_dir,
        session_id=sess_id,
        confirmation_coordinator=conf,
    )
    ctx.services["files"] = svc
    return svc


def _map_file_error_outcome(error_code: str) -> tuple[ActionResultStatus, ActionOutcome]:
    if error_code == "FILES_FEATURE_DISABLED":
        return ActionResultStatus.FAILED, ActionOutcome.FEATURE_DISABLED
    if error_code in {
        "ROOT_NOT_APPROVED",
        "ROOT_APPROVAL_REQUIRED",
        "PROTECTED_PATH_BLOCKED",
        "PATH_TRAVERSAL_BLOCKED",
        "PATH_OUTSIDE_APPROVED_ROOTS",
    }:
        return ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED
    if error_code in {"ROOT_NOT_FOUND", "FILE_NOT_FOUND"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_NOT_FOUND
    if error_code in {"FILE_REFERENCE_STALE", "SEARCH_SNAPSHOT_EXPIRED"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_CHANGED
    if error_code == "SEARCH_CANCELLED":
        return ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED
    if error_code == "SEARCH_TIMEOUT":
        return ActionResultStatus.FAILED, ActionOutcome.TIMEOUT
    if error_code in {
        "INVALID_SEARCH_FILTER",
        "PATH_VALIDATION_FAILED",
        "ROOT_INVALID",
        "SEARCH_DEPTH_LIMIT_EXCEEDED",
    }:
        return ActionResultStatus.FAILED, ActionOutcome.INVALID_ARGUMENT
    return ActionResultStatus.FAILED, ActionOutcome.FAILED


def _error_result(req: ToolRequest, exc: FileControlError, method: str) -> ActionResult:
    st, out = _map_file_error_outcome(exc.error_code)
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=st,
        outcome=out,
        safe_message=exc.message,
        error_code=exc.error_code,
        observed_state={"error_details": exc.details, "remediation": exc.remediation},
        verification={"method": method, "verified": False},
    )


def _summary_to_action_result(
    req: ToolRequest,
    summary: FileSearchSummary,
    *,
    method: str,
) -> ActionResult:
    if summary.status == "DRY_RUN":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=summary.message,
            observed_state=summary.to_dict(include_full_paths=True),
            verification={"method": method, "verified": False},
        )
    if summary.status == "CANCELLED":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=summary.message,
            error_code=summary.error_code or "SEARCH_CANCELLED",
            observed_state=summary.to_dict(include_full_paths=True),
            verification={"method": method, "verified": False},
        )
    if summary.status == "TIMEOUT":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TIMEOUT,
            safe_message=summary.message,
            error_code=summary.error_code or "SEARCH_TIMEOUT",
            observed_state=summary.to_dict(include_full_paths=True),
            verification={"method": method, "verified": False},
        )

    outcome = ActionOutcome.PARTIALLY_EXECUTED if summary.partial else ActionOutcome.VERIFIED
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=outcome,
        safe_message=summary.message,
        observed_state=summary.to_dict(include_full_paths=True),
        verification={
            "method": method,
            "verified": True,
            "complete": summary.complete,
            "termination_reason": summary.termination_reason.value,
        },
        evidence=(
            VerificationEvidence(
                verification_method=method,
                required_postcondition="Execute bounded read-only scan inside approved roots",
                observed_postcondition=summary.message,
                verified=True,
            ),
        ),
    )


def handle_files_list_roots(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx)
    if req.dry_run:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message="Dry-run: would enumerate configured and Windows Known Folder search roots.",
            observed_state={"dry_run": True},
            verification={"method": "FILESYSTEM_ROOT_DISCOVERY", "verified": False},
        )
    data = svc.list_roots()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"Inspected {len(data['roots'])} root(s); {data['approved_count']} approved and searchable.",
        observed_state=data,
        verification={"method": "FILESYSTEM_ROOT_DISCOVERY", "verified": True},
        evidence=(
            VerificationEvidence(
                verification_method="FILESYSTEM_ROOT_DISCOVERY",
                required_postcondition="Discover and report approval state of configured search roots",
                observed_postcondition=f"{len(data['roots'])} root(s) inspected ({data['approved_count']} approved)",
                verified=True,
            ),
        ),
    )


def handle_files_find(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx)
    args = req.arguments
    try:
        summary = svc.find(
            root=args.get("root"),
            subpath=args.get("subpath"),
            query=args.get("query"),
            match_mode=str(args.get("match_mode", "contains")),
            extension=args.get("extension"),
            file_type=args.get("file_type"),
            entry_type=str(args.get("entry_type", "any")),
            min_size_bytes=args.get("min_size_bytes"),
            max_size_bytes=args.get("max_size_bytes"),
            modified_after=args.get("modified_after"),
            modified_before=args.get("modified_before"),
            modified_window=args.get("modified_window"),
            latest=bool(args.get("latest", False)),
            sort_by=str(args.get("sort_by", "relevance")),
            max_depth=args.get("max_depth"),
            limit=args.get("limit"),
            timeout_seconds=args.get("timeout_seconds"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        return _summary_to_action_result(req, summary, method="BOUNDED_SCOPED_FILE_SEARCH")
    except FileControlError as exc:
        return _error_result(req, exc, "BOUNDED_SCOPED_FILE_SEARCH")


def handle_files_list_directory(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx)
    args = req.arguments
    try:
        summary = svc.list_directory(
            root=str(args["root"]),
            subpath=args.get("subpath"),
            entry_type=str(args.get("entry_type", "any")),
            sort_by=str(args.get("sort_by", "name_asc")),
            limit=args.get("limit"),
            timeout_seconds=args.get("timeout_seconds"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        return _summary_to_action_result(req, summary, method="BOUNDED_DIRECTORY_LISTING")
    except FileControlError as exc:
        return _error_result(req, exc, "BOUNDED_DIRECTORY_LISTING")


def handle_files_find_latest(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx)
    args = req.arguments
    try:
        summary = svc.find_latest(
            root=args.get("root"),
            extension=args.get("extension"),
            file_type=args.get("file_type"),
            limit=int(args.get("limit", 5)),
            max_depth=args.get("max_depth"),
            timeout_seconds=args.get("timeout_seconds"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        return _summary_to_action_result(req, summary, method="BOUNDED_SCOPED_FILE_SEARCH")
    except FileControlError as exc:
        return _error_result(req, exc, "BOUNDED_SCOPED_FILE_SEARCH")


def handle_files_get_metadata(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx)
    args = req.arguments
    try:
        res = svc.get_metadata(
            index=args.get("index"),
            path=args.get("path"),
            snapshot_id=args.get("snapshot_id"),
            root=args.get("root"),
            dry_run=req.dry_run,
        )
        if isinstance(res, dict) and res.get("dry_run"):
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.DRY_RUN_COMPLETED,
                safe_message="Dry-run: metadata target validated without accessing file contents.",
                observed_state=res,
                verification={"method": "FILE_METADATA_OBSERVATION", "verified": False},
            )
        assert isinstance(res, FileSearchMatch)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Verified metadata for {res.entry_type} '{res.name}' ({res.size_bytes if res.size_bytes is not None else 0} bytes).",
            observed_state={"item": res.to_dict(include_full_path=True)},
            verification={"method": "FILE_METADATA_OBSERVATION", "verified": True},
            evidence=(
                VerificationEvidence(
                    verification_method="FILE_METADATA_OBSERVATION",
                    required_postcondition="Verify target metadata inside approved roots without reading file contents",
                    observed_postcondition=f"Observed metadata for '{res.name}' inside '{res.root_id}'",
                    verified=True,
                ),
            ),
        )
    except FileControlError as exc:
        return _error_result(req, exc, "FILE_METADATA_OBSERVATION")


def handle_files_search_status(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx)
    if req.dry_run:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message="Dry-run: would inspect current session file search status.",
            observed_state={"dry_run": True},
            verification={"method": "SEARCH_CONTEXT_OBSERVATION", "verified": False},
        )
    st = svc.search_status()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"File search enabled={st['enabled']}, approved_roots={st['approved_root_count']}, active_snapshots={st['snapshot']['active_snapshots']}.",
        observed_state=st,
        verification={"method": "SEARCH_CONTEXT_OBSERVATION", "verified": True},
    )


def handle_files_clear_search_context(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx)
    if req.dry_run:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message="Dry-run: would clear session file search snapshots.",
            observed_state={"dry_run": True},
            verification={"method": "SEARCH_CONTEXT_OBSERVATION", "verified": False},
        )
    res = svc.clear_search_context()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"Cleared {res['cleared_snapshots']} temporary file search snapshot(s).",
        observed_state=res,
        verification={"method": "SEARCH_CONTEXT_OBSERVATION", "verified": True},
    )


def _map_mutation_error_outcome(error_code: str) -> tuple[ActionResultStatus, ActionOutcome]:
    if error_code == "FILE_WRITE_DISABLED":
        return ActionResultStatus.FAILED, ActionOutcome.FEATURE_DISABLED
    if error_code in {
        "FILE_WRITE_PERMISSION_DENIED",
        "PROTECTED_PATH",
        "PATH_OUTSIDE_APPROVED_ROOT",
        "ROOT_MUTATION_FORBIDDEN",
        "REPARSE_POINT_REJECTED",
    }:
        return ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED
    if error_code in {"CONFIRMATION_REQUIRED", "CONFIRMATION_INVALID", "CONFIRMATION_EXPIRED"}:
        st = ActionResultStatus.NEEDS_CONFIRMATION if error_code == "CONFIRMATION_REQUIRED" else ActionResultStatus.FAILED
        return st, ActionOutcome.PERMISSION_DENIED
    if error_code in {"PARENT_DIRECTORY_NOT_FOUND", "SOURCE_NOT_FOUND"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_NOT_FOUND
    if error_code in {"FILE_REFERENCE_STALE", "SOURCE_IDENTITY_CHANGED", "PARENT_IDENTITY_CHANGED"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_CHANGED
    if error_code == "MUTATION_AMBIGUOUS":
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_AMBIGUOUS
    if error_code == "CANCELLED":
        return ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED
    if error_code == "MUTATION_TIMEOUT":
        return ActionResultStatus.FAILED, ActionOutcome.TIMEOUT
    if error_code in {
        "INVALID_FILENAME",
        "RESERVED_FILENAME",
        "UNSUPPORTED_FILE_EXTENSION",
        "EXTENSION_CHANGE_NOT_ALLOWED",
        "CROSS_DIRECTORY_MOVE_UNSUPPORTED",
        "SOURCE_TYPE_MISMATCH",
    }:
        return ActionResultStatus.FAILED, ActionOutcome.INVALID_ARGUMENT
    if error_code in {"CASE_ONLY_RENAME_UNSUPPORTED", "NONEMPTY_FOLDER_UNSUPPORTED"}:
        return ActionResultStatus.FAILED, ActionOutcome.UNSUPPORTED
    return ActionResultStatus.FAILED, ActionOutcome.FAILED


def _mutation_error_result(req: ToolRequest, exc: FileMutationError, method: str) -> ActionResult:
    st, out = _map_mutation_error_outcome(exc.error_code)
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


def _mutation_result_to_action(
    req: ToolRequest,
    res: MutationExecutionResult,
    *,
    method: str,
) -> ActionResult:
    observed = res.to_observed_dict()
    observed["mutation_outcome"] = res.outcome.value

    if res.outcome == MutationOutcome.DRY_RUN_COMPLETED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res.message,
            observed_state=observed,
            side_effect_possible=False,
            verification={"method": method, "verified": False},
            warnings=list(res.warnings),
        )
    if res.outcome == MutationOutcome.CONFIRMATION_REQUIRED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.NEEDS_CONFIRMATION,
            outcome=ActionOutcome.PERMISSION_DENIED,
            safe_message=res.message,
            observed_state=observed,
            error_code="CONFIRMATION_REQUIRED",
            confirmation_reference=res.confirmation_reference,
            side_effect_possible=False,
            verification={"method": method, "verified": False},
            warnings=list(res.warnings),
        )
    if res.outcome == MutationOutcome.DESTINATION_COLLISION:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.FAILED,
            safe_message=res.message,
            observed_state=observed,
            error_code=res.error_code or "DESTINATION_ALREADY_EXISTS",
            side_effect_possible=False,
            verification={"method": method, "verified": True},
            warnings=list(res.warnings),
        )
    if res.outcome == MutationOutcome.CANCELLED_AFTER_MUTATION:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=res.message,
            observed_state=observed,
            error_code="CANCELLED",
            side_effect_possible=res.side_effect_possible,
            verification={"method": method, "verified": res.verified},
            warnings=list(res.warnings),
        )
    if res.outcome in {MutationOutcome.MUTATION_SUBMITTED_UNVERIFIED, MutationOutcome.PARTIAL_EXECUTION}:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.PARTIALLY_EXECUTED if res.outcome == MutationOutcome.PARTIAL_EXECUTION else ActionOutcome.UNVERIFIED,
            safe_message=res.message,
            observed_state=observed,
            error_code=res.error_code or "MUTATION_UNVERIFIED",
            side_effect_possible=True,
            verification={"method": method, "verified": False},
            warnings=list(res.warnings),
        )

    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=res.message,
        observed_state=observed,
        side_effect_possible=res.side_effect_possible,
        verification={"method": method, "verified": True},
        evidence=(
            VerificationEvidence(
                verification_method=method,
                required_postcondition="Execute exclusive/no-replace filesystem mutation and verify resulting state",
                observed_postcondition=res.message,
                verified=True,
            ),
        ),
        warnings=list(res.warnings),
    )


def _reject_overwrite_if_requested(args: dict[str, Any]) -> None:
    if args.get("overwrite") is True or args.get("force") is True:
        raise FileMutationError(
            "FILE_WRITE_PERMISSION_DENIED",
            "Overwriting or forcing replacement is prohibited in Phase 04 Part 4.2.",
        )


def handle_files_create_folder(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx).mutation_service
    args = req.arguments
    try:
        _reject_overwrite_if_requested(args)
        res = svc.create_folder(
            request_id=req.request_id,
            root=args.get("root"),
            relative_parent=str(args.get("relative_parent") or ""),
            name=args.get("name"),
            path=args.get("path"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        return _mutation_result_to_action(req, res, method="FILESYSTEM_METADATA_READBACK")
    except FileMutationError as exc:
        return _mutation_error_result(req, exc, "FILESYSTEM_METADATA_READBACK")


def handle_files_create_file(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx).mutation_service
    args = req.arguments
    try:
        _reject_overwrite_if_requested(args)
        res = svc.create_file(
            request_id=req.request_id,
            root=args.get("root"),
            relative_parent=str(args.get("relative_parent") or ""),
            name=args.get("name"),
            path=args.get("path"),
            default_text_extension=args.get("default_text_extension"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        return _mutation_result_to_action(req, res, method="FILESYSTEM_METADATA_READBACK")
    except FileMutationError as exc:
        return _mutation_error_result(req, exc, "FILESYSTEM_METADATA_READBACK")


def handle_files_rename_file(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx).mutation_service
    args = req.arguments
    try:
        _reject_overwrite_if_requested(args)
        res = svc.rename(
            request_id=req.request_id,
            expected_entry_type="file",
            root=args.get("root"),
            source_relative_path=args.get("source_relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            new_name=str(args["new_name"]),
            dry_run=req.dry_run,
            confirmation_reference=req.confirmation_reference,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        return _mutation_result_to_action(req, res, method="FILESYSTEM_IDENTITY_READBACK")
    except FileMutationError as exc:
        return _mutation_error_result(req, exc, "FILESYSTEM_IDENTITY_READBACK")


def handle_files_rename_folder(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx).mutation_service
    args = req.arguments
    try:
        _reject_overwrite_if_requested(args)
        res = svc.rename(
            request_id=req.request_id,
            expected_entry_type="directory",
            root=args.get("root"),
            source_relative_path=args.get("source_relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            new_name=str(args["new_name"]),
            dry_run=req.dry_run,
            confirmation_reference=req.confirmation_reference,
            cancel_token=getattr(ctx, "cancellation_token", None),
        )
        return _mutation_result_to_action(req, res, method="FILESYSTEM_IDENTITY_READBACK")
    except FileMutationError as exc:
        return _mutation_error_result(req, exc, "FILESYSTEM_IDENTITY_READBACK")


def handle_files_inspect_mutation(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx).mutation_service
    args = req.arguments
    try:
        pre = svc.inspect_mutation(
            operation=str(args["operation"]),
            root=str(args["root"]),
            name_or_new_name=str(args["name"]),
            relative_parent=str(args.get("relative_parent") or ""),
            source_relative_path=args.get("source_relative_path"),
        )
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=pre["message"],
            observed_state={"preflight": pre},
            side_effect_possible=False,
            verification={"method": "MUTATION_PREFLIGHT", "verified": True},
        )
    except FileMutationError as exc:
        return _mutation_error_result(req, exc, "MUTATION_PREFLIGHT")


def handle_files_last_mutation(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx).mutation_service
    data = svc.last_mutation()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=(
            f"Last mutation: {data['receipt']['operation']} -> {data['receipt']['destination_relative_path']} ({data['receipt']['verification_status']})."
            if data["has_last_mutation"]
            else "No filesystem mutations recorded in the current session."
        ),
        observed_state=data,
        side_effect_possible=False,
        verification={"method": "MUTATION_RECEIPT_OBSERVATION", "verified": True},
    )


def handle_files_mutation_capabilities(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _files_service(ctx).mutation_service
    caps = svc.get_capabilities()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=(
            f"File mutations enabled={caps['mutations_enabled']}, "
            f"allow_overwrite={caps['policies']['allow_overwrite']}, "
            f"require_rename_confirmation={caps['policies']['require_rename_confirmation']}."
        ),
        observed_state=caps,
        side_effect_possible=False,
        verification={"method": "MUTATION_POLICY_OBSERVATION", "verified": True},
    )


def _text_service(ctx: Any) -> TextToolService:
    svc = ctx.services.get("text")
    if isinstance(svc, TextToolService):
        if getattr(ctx, "session_id", None):
            svc.set_session_id(str(ctx.session_id))
        return svc

    files_svc = _files_service(ctx)
    mgr = ctx.services.get("config_manager")
    text_gui_cfg = None
    if mgr is not None and hasattr(mgr, "get_config"):
        text_gui_cfg = mgr.get_config().text_gui
    elif getattr(ctx, "config_snapshot", None) is not None:
        text_gui_cfg = ctx.config_snapshot.config.text_gui

    sess_id = str(getattr(ctx, "session_id", None) or "default")
    conf = ctx.services.get("confirmation_coordinator")
    typing_svc = ctx.services.get("gui_typing_service")
    svc = TextToolService(
        file_tool_service=files_svc,
        config_manager=mgr if isinstance(mgr, ConfigurationManager) else None,
        text_gui_config=text_gui_cfg,
        session_id=sess_id,
        confirmation_coordinator=conf if isinstance(conf, ToolConfirmationCoordinator) else None,
        typing_service=typing_svc,
    )
    ctx.services["text"] = svc
    return svc


def _map_text_error_outcome(code: str) -> tuple[ActionResultStatus, ActionOutcome]:
    if code in {
        "TEXT_READ_PERMISSION_DENIED",
        "TEXT_WRITE_PERMISSION_DENIED",
        "TEXT_REPLACEMENT_PERMISSION_DENIED",
        "PROTECTED_PATH",
        "PATH_OUTSIDE_APPROVED_ROOT",
    }:
        return ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED
    if code == "TEXT_FEATURE_DISABLED":
        return ActionResultStatus.FAILED, ActionOutcome.FEATURE_DISABLED
    if code in {"SOURCE_NOT_FOUND", "TEXT_TARGET_NOT_FOUND", "TEXT_MATCH_NOT_FOUND"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_NOT_FOUND
    if code in {"TEXT_MATCH_AMBIGUOUS", "TEXT_SELECTION_UNCERTAIN"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_AMBIGUOUS
    if code in {"TEXT_CONTENT_CONFLICT", "TEXT_CONTENT_VERSION_STALE", "CLIPBOARD_CHANGED_EXTERNALLY"}:
        return ActionResultStatus.FAILED, ActionOutcome.TARGET_CHANGED
    if code in {"TEXT_TIMEOUT", "CANCELLED"}:
        return (
            (ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED)
            if code == "CANCELLED"
            else (ActionResultStatus.FAILED, ActionOutcome.TIMEOUT)
        )
    if code in {"TEXT_FILE_UNSUPPORTED", "TEXT_ENCODING_UNSUPPORTED", "TEXT_TARGET_UNSUPPORTED", "TEXT_METADATA_UNSUPPORTED"}:
        return ActionResultStatus.FAILED, ActionOutcome.UNSUPPORTED
    if code in {"TEXT_PAYLOAD_TOO_LARGE", "TEXT_FILE_TOO_LARGE", "FILE_NOT_EMPTY"}:
        return ActionResultStatus.FAILED, ActionOutcome.INVALID_ARGUMENT
    return ActionResultStatus.FAILED, ActionOutcome.FAILED


def _text_error_result(req: ToolRequest, exc: TextControlError, method: str) -> ActionResult:
    st, out = _map_text_error_outcome(exc.error_code)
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


def _text_edit_result_to_action(req: ToolRequest, res: TextEditExecutionResult, *, method: str) -> ActionResult:
    obs = res.to_observed_dict()
    if res.outcome == TextEditOutcome.DRY_RUN_COMPLETED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res.message,
            observed_state=obs,
            side_effect_possible=False,
            verification={"method": method, "verified": False},
            warnings=list(res.warnings),
        )
    if res.outcome == TextEditOutcome.CONFIRMATION_REQUIRED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.NEEDS_CONFIRMATION,
            outcome=ActionOutcome.PERMISSION_DENIED,
            safe_message=res.message,
            observed_state=obs,
            error_code="CONFIRMATION_REQUIRED",
            confirmation_reference=res.confirmation_reference,
            side_effect_possible=False,
            verification={"method": method, "verified": False},
            warnings=list(res.warnings),
        )
    if res.outcome == TextEditOutcome.NO_CONTENT_CHANGE:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.ALREADY_IN_REQUESTED_STATE,
            safe_message=res.message,
            observed_state=obs,
            error_code="NO_CONTENT_CHANGE",
            side_effect_possible=False,
            verification={"method": method, "verified": True},
        )
    if res.outcome == TextEditOutcome.CANCELLED_AFTER_COMMIT:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=res.message,
            observed_state=obs,
            error_code="CANCELLED",
            side_effect_possible=True,
            verification={"method": method, "verified": res.verified},
            warnings=list(res.warnings),
        )
    if res.verified:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=res.message,
            observed_state=obs,
            side_effect_possible=res.side_effect_possible,
            verification={"method": method, "verified": True},
            warnings=list(res.warnings),
            evidence=(
                VerificationEvidence(
                    verification_method=method,
                    required_postcondition=f"Atomic write & hash verification for {res.relative_path}",
                    observed_postcondition=f"outcome={res.outcome.value}, size={res.resulting_size_bytes}, hash_match={res.content_hash_match}",
                    verified=True,
                ),
            ),
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.PARTIALLY_EXECUTED if res.outcome == TextEditOutcome.PARTIAL_EXECUTION else ActionOutcome.UNVERIFIED,
        safe_message=res.message,
        observed_state=obs,
        error_code=res.error_code or "TEXT_WRITE_UNVERIFIED",
        side_effect_possible=res.side_effect_possible,
        verification={"method": method, "verified": False},
        warnings=list(res.warnings),
    )


def handle_files_read_text(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    args = req.arguments
    try:
        res = svc.read_text(
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            encoding=args.get("encoding"),
            max_characters=args.get("max_characters"),
            dry_run=req.dry_run,
        )
        if isinstance(res, dict):
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.DRY_RUN_COMPLETED,
                safe_message=f"Dry-run: '{res['relative_path']}' is eligible for plain-text reading.",
                observed_state=res,
                side_effect_possible=False,
                verification={"method": "BOUNDED_TEXT_READ", "verified": False},
            )
        assert isinstance(res, TextReadResult)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Read {res.character_count} chars ({res.encoding}, {res.newline_style.value}) from '{res.relative_path}'.",
            observed_state=res.to_dict(),
            side_effect_possible=False,
            verification={"method": "BOUNDED_TEXT_READ", "verified": True},
            warnings=list(res.warnings),
        )
    except TextControlError as exc:
        return _text_error_result(req, exc, "BOUNDED_TEXT_READ")


def handle_files_create_text(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    args = req.arguments
    if bool(args.get("overwrite", False)):
        return _text_error_result(
            req,
            TextControlError("DESTINATION_ALREADY_EXISTS", "Overwrite is forbidden in Part 4.3 create_text."),
            "ATOMIC_TEXT_HASH_READBACK",
        )
    try:
        res = svc.create_text(
            request_id=req.request_id,
            root=str(args["root"]),
            name=str(args["name"]),
            relative_parent=str(args.get("relative_parent") or ""),
            text=str(args["text"]),
            encoding=args.get("encoding"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
            timeout_seconds=args.get("timeout_seconds"),
        )
        return _text_edit_result_to_action(req, res, method="ATOMIC_TEXT_HASH_READBACK")
    except TextControlError as exc:
        return _text_error_result(req, exc, "ATOMIC_TEXT_HASH_READBACK")


def handle_files_initialize_text(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    args = req.arguments
    try:
        res = svc.initialize_text(
            request_id=req.request_id,
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            text=str(args["text"]),
            expected_version_id=args.get("expected_version_id"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
            timeout_seconds=args.get("timeout_seconds"),
        )
        return _text_edit_result_to_action(req, res, method="ATOMIC_TEXT_HASH_READBACK")
    except TextControlError as exc:
        return _text_error_result(req, exc, "ATOMIC_TEXT_HASH_READBACK")


def handle_files_append_text(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    args = req.arguments
    try:
        res = svc.append_text(
            request_id=req.request_id,
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            text=str(args["text"]),
            append_newline=bool(args.get("append_newline", False)),
            expected_version_id=args.get("expected_version_id"),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
            timeout_seconds=args.get("timeout_seconds"),
        )
        return _text_edit_result_to_action(req, res, method="ATOMIC_TEXT_HASH_READBACK")
    except TextControlError as exc:
        return _text_error_result(req, exc, "ATOMIC_TEXT_HASH_READBACK")


def handle_files_replace_text(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    args = req.arguments
    try:
        res = svc.replace_text(
            request_id=req.request_id,
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            old_text=str(args["old_text"]),
            new_text=str(args["new_text"]),
            occurrence=str(args.get("occurrence", "unspecified")),
            occurrence_index=args.get("occurrence_index"),
            expected_version_id=args.get("expected_version_id"),
            dry_run=req.dry_run,
            confirmation_reference=req.confirmation_reference,
            cancel_token=getattr(ctx, "cancellation_token", None),
            timeout_seconds=args.get("timeout_seconds"),
        )
        return _text_edit_result_to_action(req, res, method="ATOMIC_TEXT_HASH_READBACK")
    except TextControlError as exc:
        return _text_error_result(req, exc, "ATOMIC_TEXT_HASH_READBACK")


def handle_files_replace_content(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    args = req.arguments
    try:
        res = svc.replace_content(
            request_id=req.request_id,
            root=args.get("root"),
            relative_path=args.get("relative_path"),
            index=args.get("index"),
            snapshot_id=args.get("snapshot_id"),
            text=str(args["text"]),
            expected_version_id=args.get("expected_version_id"),
            dry_run=req.dry_run,
            confirmation_reference=req.confirmation_reference,
            cancel_token=getattr(ctx, "cancellation_token", None),
            timeout_seconds=args.get("timeout_seconds"),
        )
        return _text_edit_result_to_action(req, res, method="ATOMIC_TEXT_HASH_READBACK")
    except TextControlError as exc:
        return _text_error_result(req, exc, "ATOMIC_TEXT_HASH_READBACK")


def handle_files_preview_edit(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    args = req.arguments
    try:
        op = args.get("operation")
        if not op:
            data = svc.editing_service.preview_last_or_edit()
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.VERIFIED,
                safe_message=(
                    f"Latest planned diff ready ({data['preview']['changed_lines']} changed lines)."
                    if data["has_preview"]
                    else data["message"]
                ),
                observed_state=data,
                side_effect_possible=False,
                verification={"method": "DIFF_PREVIEW_ONLY", "verified": True},
            )
        kwargs: dict[str, Any] = {
            "request_id": req.request_id,
            "root": args.get("root"),
            "relative_path": args.get("relative_path"),
            "index": args.get("index"),
            "snapshot_id": args.get("snapshot_id"),
            "text": args.get("text") or "",
            "expected_version_id": args.get("expected_version_id"),
        }
        if str(op).lower() == "create_text":
            kwargs = {
                "request_id": req.request_id,
                "root": str(args.get("root") or ""),
                "name": str(args.get("name") or ""),
                "relative_parent": str(args.get("relative_parent") or ""),
                "text": str(args.get("text") or ""),
            }
        elif str(op).lower() == "replace_text":
            kwargs["old_text"] = args.get("old_text")
            kwargs["new_text"] = args.get("new_text")
            kwargs["occurrence"] = str(args.get("occurrence", "unspecified"))
            kwargs["occurrence_index"] = args.get("occurrence_index")
        elif str(op).lower() == "append_text":
            kwargs["append_newline"] = bool(args.get("append_newline", False))
        res = svc.preview_edit(operation=str(op), **kwargs)
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=f"Preview generated for {res.operation.value} on '{res.relative_path}'.",
            observed_state=res.to_observed_dict(),
            side_effect_possible=False,
            verification={"method": "DIFF_PREVIEW_ONLY", "verified": True},
        )
    except TextControlError as exc:
        return _text_error_result(req, exc, "DIFF_PREVIEW_ONLY")


def handle_files_last_edit(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    data = svc.last_edit()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=(
            f"Last text edit: {data['receipt']['operation']} -> {data['receipt']['relative_path']} ({data['receipt']['verification_status']})."
            if data["has_last_edit"]
            else "No plain-text edit operations recorded in the current session."
        ),
        observed_state=data,
        side_effect_possible=False,
        verification={"method": "TEXT_RECEIPT_OBSERVATION", "verified": True},
    )


def handle_text_type(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    args = req.arguments
    use_clip = bool(args.get("use_clipboard_fallback", False))
    if use_clip and getattr(ctx, "config_snapshot", None) is not None:
        tg_cfg = getattr(ctx.config_snapshot.config, "text_gui", None)
        if tg_cfg is not None and not tg_cfg.allow_clipboard_fallback:
            return _text_error_result(
                req,
                TextControlError(
                    "CLIPBOARD_PRESERVATION_UNSUPPORTED",
                    "Clipboard fallback is disabled by policy ('allow_clipboard_fallback = false'; requires 'text.clipboard_paste' permission).",
                ),
                "UNICODE_GUI_INSERTION",
            )
    try:
        res: GuiTypingResult = svc.type_text(
            target=str(args["target"]),
            text=str(args["text"]),
            use_clipboard_fallback=use_clip,
            allow_replace_selection=bool(args.get("allow_replace_selection", False)),
            allow_readback_verification=bool(args.get("allow_readback_verification", False)),
            dry_run=req.dry_run,
            cancel_token=getattr(ctx, "cancellation_token", None),
            timeout_seconds=args.get("timeout_seconds"),
            typing_delay_ms=int(args.get("typing_delay_ms", 10)),
        )
        obs = res.to_dict()
        if res.outcome == GuiTextOutcome.DRY_RUN_COMPLETED:
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.DRY_RUN_COMPLETED,
                safe_message=res.message,
                observed_state=obs,
                side_effect_possible=False,
                verification={"method": "UNICODE_GUI_INSERTION", "verified": False},
            )
        if res.outcome == GuiTextOutcome.TEXT_INSERTION_CANCELLED:
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.CANCELLED,
                outcome=ActionOutcome.CANCELLED,
                safe_message=res.message,
                observed_state=obs,
                error_code="CANCELLED",
                side_effect_possible=res.side_effect_possible,
                verification={"method": "UNICODE_GUI_INSERTION", "verified": False},
            )
        if res.status == "FAILED":
            return ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.PARTIALLY_EXECUTED if res.code_points_submitted > 0 else ActionOutcome.FAILED,
                safe_message=res.message,
                observed_state=obs,
                error_code=res.error_code or "TEXT_INPUT_PARTIAL",
                side_effect_possible=res.side_effect_possible,
                verification={"method": "UNICODE_GUI_INSERTION", "verified": False},
            )
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED if res.actual_inserted_text_verified else ActionOutcome.INPUT_SUBMITTED,
            safe_message=res.message,
            observed_state=obs,
            side_effect_possible=True,
            warnings=list(res.warnings),
            verification={
                "method": "CONTROL_TEXT_READBACK" if res.actual_inserted_text_verified else "SENDINPUT_UNICODE_SUBMITTED",
                "verified": res.actual_inserted_text_verified,
            },
        )
    except TextControlError as exc:
        return _text_error_result(req, exc, "UNICODE_GUI_INSERTION")


def handle_text_inspect_target(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _text_service(ctx)
    args = req.arguments
    try:
        insp = svc.inspect_target(
            target=str(args["target"]),
            require_foreground=bool(args.get("require_foreground", False)),
        )
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=(
                f"Target '{insp.app_display_name}' classified as {insp.classification.value} "
                f"(editable={insp.editable_control_verified}, multiline={insp.multiline_capable})."
            ),
            observed_state={"target_inspection": insp.to_dict()},
            side_effect_possible=False,
            verification={"method": "GUI_TARGET_INSPECTION", "verified": True},
        )
    except TextControlError as exc:
        return _text_error_result(req, exc, "GUI_TARGET_INSPECTION")
