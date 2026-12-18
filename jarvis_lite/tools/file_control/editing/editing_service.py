"""Centralized TextEditingService coordinating bounded read, backup, atomic commit, confirmation, and receipts."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.errors import ToolPermissionError
from jarvis_lite.tools.file_control.editing.atomic_writer import AtomicTextWriter
from jarvis_lite.tools.file_control.editing.backup_manager import TextBackupManager
from jarvis_lite.tools.file_control.editing.edit_planner import (
    plan_create_text_file,
    plan_text_edit,
)
from jarvis_lite.tools.file_control.editing.edit_receipts import TextEditReceiptStore
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import (
    OccurrencePolicy,
    TextEditOutcome,
    TextEditPlan,
    TextEditReceipt,
    TextOperation,
    TextReadResult,
)
from jarvis_lite.tools.file_control.editing.text_reader import read_approved_text_file
from jarvis_lite.tools.file_control.editing.verification import verify_written_text_file
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import FileSearchRequest, SortOrder
from jarvis_lite.tools.file_control.path_validator import is_within_root
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from jarvis_lite.tools.file_control.search_service import FileSearchService
from jarvis_lite.tools.file_control.verification import verify_live_target

_TEXT_EDIT_LOGGER = logging.getLogger("jarvis_lite.files.text_editing")


@dataclass(frozen=True)
class TextEditExecutionResult:
    status: str  # OK, FAILED, NEEDS_CONFIRMATION, CANCELLED
    outcome: TextEditOutcome
    operation: TextOperation
    root_id: str
    relative_path: str
    verified: bool
    side_effect_possible: bool
    backup_created: bool
    backup_verified: bool
    atomic_replacement_completed: bool
    content_hash_match: bool
    original_size_bytes: int
    resulting_size_bytes: int
    encoding: str
    newline_style: str
    message: str
    error_code: str | None = None
    confirmation_reference: str | None = None
    preview: dict[str, Any] | None = None
    backup_reference: dict[str, Any] | None = None
    receipt: TextEditReceipt | None = None
    warnings: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    def to_observed_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "operation": self.operation.value,
            "root": self.root_id,
            "relative_path": self.relative_path,
            "verified": self.verified,
            "side_effect_possible": self.side_effect_possible,
            "backup_created": self.backup_created,
            "backup_verified": self.backup_verified,
            "atomic_replacement_completed": self.atomic_replacement_completed,
            "content_hash_match": self.content_hash_match,
            "original_size_bytes": self.original_size_bytes,
            "resulting_size_bytes": self.resulting_size_bytes,
            "encoding": self.encoding,
            "newline_style": self.newline_style,
            "text_outcome": self.outcome.value,
        }
        if self.confirmation_reference:
            data["confirmation_reference"] = self.confirmation_reference
        if self.preview is not None:
            data["preview"] = self.preview
        if self.backup_reference is not None:
            data["backup_reference"] = self.backup_reference
        if self.receipt is not None:
            data["receipt"] = self.receipt.to_dict()
        if self.extra:
            data.update(self.extra)
        return data


class TextEditingService:
    """Thread-safe, backup-protected, atomic plain-text editing & reading orchestrator."""

    def __init__(
        self,
        *,
        config: FilesConfig,
        root_registry: ApprovedRootRegistry,
        search_service: FileSearchService,
        confirmation_coordinator: ToolConfirmationCoordinator | None = None,
        project_root: Path | None = None,
        session_id: str = "default",
    ) -> None:
        self._config = config
        self._root_registry = root_registry
        self._search_service = search_service
        self._confirmation = confirmation_coordinator or ToolConfirmationCoordinator(ttl_seconds=60.0)
        self._project_root = project_root
        self._session_id = session_id
        self._backup_mgr = TextBackupManager(config=config.text.backups, project_root=project_root)
        self._writer = AtomicTextWriter()
        self._receipts = TextEditReceiptStore(session_id=session_id, max_receipts=20)
        self._last_preview: TextEditPlan | None = None

    @property
    def backup_manager(self) -> TextBackupManager:
        return self._backup_mgr

    @property
    def receipt_store(self) -> TextEditReceiptStore:
        return self._receipts

    def set_session_id(self, session_id: str) -> None:
        if session_id and session_id != self._session_id:
            self._session_id = session_id
            self._receipts.set_session_id(session_id)
            self._last_preview = None

    def _resolve_target_reference(
        self,
        *,
        root: str | None,
        relative_path: str | None,
        index: int | None,
        snapshot_id: str | None,
    ) -> tuple[str, str]:
        if index is not None and relative_path:
            raise TextControlError("TEXT_TARGET_UNSUPPORTED", "Provide either snapshot 'index' OR 'relative_path', not both.")
        if index is not None:
            try:
                _, cached = self._search_service.snapshot_store.resolve_index(index, snapshot_id=snapshot_id)
                approved_list = [r for r in self._root_registry.list_roots() if r.is_searchable]
                live = verify_live_target(
                    target_path=Path(cached.full_path),
                    approved_roots=approved_list,
                    config=self._config,
                    project_root=self._project_root,
                    snapshot_match=cached,
                )
            except FileControlError as exc:
                code = "TEXT_CONTENT_VERSION_STALE" if exc.error_code in {"FILE_REFERENCE_STALE", "SEARCH_SNAPSHOT_EXPIRED"} else "SOURCE_NOT_FOUND"
                raise TextControlError(code, exc.message) from exc
            if live.entry_type != "file":
                raise TextControlError("TEXT_FILE_UNSUPPORTED", f"Selected snapshot entry {index} is a {live.entry_type}, expected a file.")
            return live.root_id, live.relative_path

        if not relative_path or not relative_path.strip():
            raise TextControlError("SOURCE_NOT_FOUND", "Specify an approved file path or snapshot index.")
        raw_rel = relative_path.strip()
        if root and root.strip():
            return root.strip(), raw_rel

        approved_list = [r for r in self._root_registry.list_roots() if r.is_searchable and r.resolved_path is not None]
        if not approved_list:
            raise TextControlError("TEXT_READ_PERMISSION_DENIED", "No approved search roots are available.")

        hits: list[tuple[str, str]] = []
        for ar in approved_list:
            assert ar.resolved_path is not None
            cand = ar.resolved_path / raw_rel
            if is_within_root(cand, ar.resolved_path) and os.path.lexists(cand) and os.path.isfile(cand):
                hits.append((ar.root_id, raw_rel))
        if not hits and "/" not in raw_rel and "\\" not in raw_rel:
            sr = self._search_service.find(FileSearchRequest(query=raw_rel, sort_by=SortOrder.RELEVANCE, limit=5))
            exact = [(m.root_id, m.relative_path) for m in sr.matches if m.name.casefold() == raw_rel.casefold() and m.entry_type == "file"]
            hits = exact

        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise TextControlError(
                "TEXT_MATCH_AMBIGUOUS",
                f"Multiple approved files match '{raw_rel}'; please specify which root.",
                details={"candidates": [f"{r}/{p}" for r, p in hits]},
            )
        raise TextControlError("SOURCE_NOT_FOUND", f"Target file '{raw_rel}' was not found inside approved roots.")

    def read_text(
        self,
        *,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        encoding: str | None = None,
        max_characters: int | None = None,
        dry_run: bool = False,
    ) -> TextReadResult | dict[str, Any]:
        resolved_root, resolved_rel = self._resolve_target_reference(
            root=root,
            relative_path=relative_path,
            index=index,
            snapshot_id=snapshot_id,
        )
        if dry_run:
            from jarvis_lite.tools.file_control.editing.eligibility import (
                authorize_text_operation,
                validate_existing_text_target,
            )

            r_obj, rcfg = authorize_text_operation(
                root_registry=self._root_registry,
                files_config=self._config,
                root_name=resolved_root,
                operation=TextOperation.READ_TEXT,
            )
            tgt = validate_existing_text_target(
                root=r_obj,
                root_config=rcfg,
                relative_path=resolved_rel,
                operation=TextOperation.READ_TEXT,
                files_config=self._config,
                project_root=self._project_root,
            )
            return {
                "dry_run": True,
                "root": tgt.root.root_id,
                "relative_path": tgt.relative_path,
                "eligible": True,
                "size_bytes": tgt.file_identity.size_bytes if tgt.file_identity else None,
            }

        res, _, _ = read_approved_text_file(
            root_registry=self._root_registry,
            files_config=self._config,
            root_name=resolved_root,
            relative_path=resolved_rel,
            requested_encoding=encoding,
            max_characters=max_characters,
            project_root=self._project_root,
        )
        self._log_op(op=TextOperation.READ_TEXT, root=res.root_id, outcome="TEXT_READ_VERIFIED", orig_bytes=res.size_bytes, new_bytes=res.size_bytes, enc=res.encoding)
        return res

    def create_text(
        self,
        *,
        request_id: str = "req",
        root: str,
        name: str,
        relative_parent: str = "",
        text: str,
        encoding: str | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
    ) -> TextEditExecutionResult:
        plan = plan_create_text_file(
            request_id=request_id,
            root_name=root,
            relative_parent=relative_parent,
            name=name,
            text=text,
            files_config=self._config,
            root_registry=self._root_registry,
            project_root=self._project_root,
            encoding=encoding,
        )
        self._last_preview = plan
        return self._commit_plan(plan=plan, dry_run=dry_run, confirmation_reference=None, cancel_token=cancel_token, timeout_seconds=timeout_seconds)

    def edit_text(
        self,
        *,
        request_id: str = "req",
        operation: TextOperation,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        text: str = "",
        append_newline: bool = False,
        old_text: str | None = None,
        new_text: str | None = None,
        occurrence: OccurrencePolicy = OccurrencePolicy.UNSPECIFIED,
        occurrence_index: int | None = None,
        expected_version_id: str | None = None,
        dry_run: bool = False,
        confirmation_reference: str | None = None,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
    ) -> TextEditExecutionResult:
        resolved_root, resolved_rel = self._resolve_target_reference(
            root=root,
            relative_path=relative_path,
            index=index,
            snapshot_id=snapshot_id,
        )
        plan = plan_text_edit(
            request_id=request_id,
            operation=operation,
            root_name=resolved_root,
            relative_path=resolved_rel,
            files_config=self._config,
            root_registry=self._root_registry,
            project_root=self._project_root,
            text=text,
            append_newline=append_newline,
            old_text=old_text,
            new_text=new_text,
            occurrence=occurrence,
            occurrence_index=occurrence_index,
            expected_version_id=expected_version_id,
        )
        self._last_preview = plan
        return self._commit_plan(
            plan=plan,
            dry_run=dry_run,
            confirmation_reference=confirmation_reference,
            cancel_token=cancel_token,
            timeout_seconds=timeout_seconds,
        )

    def _build_confirm_identity(self, plan: TextEditPlan) -> str:
        from jarvis_lite.tools.file_control.editing.content_version import compute_sha256

        src_sha = plan.source_version.content_sha256 if plan.source_version else "new"
        res_sha = compute_sha256(plan.resulting_bytes)
        return f"{plan.root_id}:{plan.relative_path}|op={plan.operation.value}|src={src_sha}|dst={res_sha}"

    def _commit_plan(
        self,
        *,
        plan: TextEditPlan,
        dry_run: bool,
        confirmation_reference: str | None,
        cancel_token: Any,
        timeout_seconds: float | None,
    ) -> TextEditExecutionResult:
        t0 = time.monotonic()
        orig_sz = len(plan.original_bytes) if plan.original_bytes is not None else 0
        res_sz = len(plan.resulting_bytes)

        if dry_run:
            return TextEditExecutionResult(
                status="OK",
                outcome=TextEditOutcome.DRY_RUN_COMPLETED,
                operation=plan.operation,
                root_id=plan.root_id,
                relative_path=plan.relative_path,
                verified=False,
                side_effect_possible=False,
                backup_created=False,
                backup_verified=False,
                atomic_replacement_completed=False,
                content_hash_match=False,
                original_size_bytes=orig_sz,
                resulting_size_bytes=res_sz,
                encoding=plan.encoding,
                newline_style=plan.newline_style.value,
                message=f"Dry-run preview ready for {plan.operation.value} on '{plan.relative_path}'.",
                preview=plan.preview.to_dict(),
                warnings=plan.warnings,
            )

        if plan.no_change:
            return TextEditExecutionResult(
                status="OK",
                outcome=TextEditOutcome.NO_CONTENT_CHANGE,
                operation=plan.operation,
                root_id=plan.root_id,
                relative_path=plan.relative_path,
                verified=True,
                side_effect_possible=False,
                backup_created=False,
                backup_verified=False,
                atomic_replacement_completed=False,
                content_hash_match=True,
                original_size_bytes=orig_sz,
                resulting_size_bytes=res_sz,
                encoding=plan.encoding,
                newline_style=plan.newline_style.value,
                message="Proposed text is identical to current file content; no backup or write performed.",
                error_code="NO_CONTENT_CHANGE",
                preview=plan.preview.to_dict(),
            )

        tool_id_map = {
            TextOperation.CREATE_TEXT: "files.create_text",
            TextOperation.INITIALIZE_TEXT: "files.initialize_text",
            TextOperation.APPEND_TEXT: "files.append_text",
            TextOperation.REPLACE_TEXT: "files.replace_text",
            TextOperation.REPLACE_CONTENT: "files.replace_content",
        }
        tid = tool_id_map[plan.operation]
        from jarvis_lite.tools.file_control.editing.content_version import compute_sha256

        conf_args = {
            "root": plan.root_id,
            "relative_path": plan.relative_path,
            "operation": plan.operation.value,
            "resulting_sha256": compute_sha256(plan.resulting_bytes),
        }
        target_ident = self._build_confirm_identity(plan)

        if plan.confirmation_required:
            if not confirmation_reference:
                challenge = self._confirmation.issue(
                    session_id=self._session_id,
                    tool_id=tid,
                    arguments=conf_args,
                    target_identity=target_ident,
                    scope="text_replacement",
                )
                return TextEditExecutionResult(
                    status="NEEDS_CONFIRMATION",
                    outcome=TextEditOutcome.CONFIRMATION_REQUIRED,
                    operation=plan.operation,
                    root_id=plan.root_id,
                    relative_path=plan.relative_path,
                    verified=False,
                    side_effect_possible=False,
                    backup_created=False,
                    backup_verified=False,
                    atomic_replacement_completed=False,
                    content_hash_match=False,
                    original_size_bytes=orig_sz,
                    resulting_size_bytes=res_sz,
                    encoding=plan.encoding,
                    newline_style=plan.newline_style.value,
                    confirmation_reference=challenge.confirmation_id,
                    error_code="CONFIRMATION_REQUIRED",
                    message=f"Sir, '{plan.relative_path}' par replacement karne se pehle aapki confirmation chahiye (backup verify hoga).",
                    preview=plan.preview.to_dict(),
                )
            try:
                self._confirmation.verify_and_consume(
                    confirmation_id=confirmation_reference,
                    session_id=self._session_id,
                    tool_id=tid,
                    arguments=conf_args,
                    target_identity=target_ident,
                )
            except ToolPermissionError as exc:
                code = exc.error_code if exc.error_code and exc.error_code != "INTERNAL_ERROR" else "CONFIRMATION_INVALID"
                raise TextControlError(code, str(exc)) from exc

        backup_rec = None
        if plan.backup_required and plan.original_bytes is not None:
            backup_rec = self._backup_mgr.create_verified_backup(
                root_id=plan.root_id,
                source_relative_path=plan.relative_path,
                original_bytes=plan.original_bytes,
            )

        deadline = time.monotonic() + float(timeout_seconds or 10.0)
        commit_out = self._writer.execute_commit(
            plan=plan,
            max_edit_bytes=self._config.text.max_edit_bytes,
            deadline_monotonic=deadline,
            cancel_token=cancel_token,
        )

        # Invalidate snapshots since replacement creates a new file identity / updated size
        self._search_service.snapshot_store.invalidate_after_mutation(
            root_id=plan.root_id,
            affected_relative_paths=(plan.relative_path,),
            is_directory_rename=False,
        )

        vrep = verify_written_text_file(
            root_id=plan.root_id,
            root_abs=plan.resolved_root_path,
            relative_path=plan.relative_path,
            target_abs=plan.resolved_target_path,
            parent_abs=plan.resolved_parent_path,
            expected_bytes=plan.resulting_bytes,
            expected_sha256=commit_out.intended_sha256,
            max_result_bytes=self._config.text.max_result_bytes,
        )

        backup_ref = backup_rec.to_public_dict() if backup_rec else None
        receipt = self._receipts.record(
            request_id=plan.request_id,
            operation=plan.operation,
            root_id=plan.root_id,
            relative_path=plan.relative_path,
            source_version_id=plan.source_version.version_id if plan.source_version else None,
            destination_version=vrep.destination_version,
            backup_reference=backup_ref,
            mutation_submitted=True,
            verification_status=vrep.verification_status,
            side_effect_possible=True,
            warnings=vrep.warnings,
        )

        if commit_out.cancelled_after_commit:
            final_outcome = TextEditOutcome.CANCELLED_AFTER_COMMIT
            status = "CANCELLED"
            err_code: str | None = "CANCELLED"
        elif vrep.verified:
            if plan.operation == TextOperation.CREATE_TEXT:
                final_outcome = TextEditOutcome.TEXT_CREATED_VERIFIED
            elif plan.operation == TextOperation.INITIALIZE_TEXT:
                final_outcome = TextEditOutcome.TEXT_INITIALIZED_VERIFIED
            else:
                final_outcome = TextEditOutcome.TEXT_EDIT_VERIFIED
            status = "OK"
            err_code = None
        else:
            final_outcome = TextEditOutcome.PARTIAL_EXECUTION if vrep.verification_status == "PARTIAL" else TextEditOutcome.TEXT_WRITE_SUBMITTED_UNVERIFIED
            status = "OK"
            err_code = "TEXT_WRITE_UNVERIFIED"

        self._log_op(
            op=plan.operation,
            root=plan.root_id,
            outcome=final_outcome.value,
            orig_bytes=orig_sz,
            new_bytes=vrep.size_bytes if vrep.size_bytes is not None else res_sz,
            enc=plan.encoding,
            duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
        )

        extra: dict[str, Any] = {}
        if vrep.destination_version is not None:
            extra["new_version_id"] = vrep.destination_version.version_id
            extra["content_sha256"] = vrep.destination_version.content_sha256

        return TextEditExecutionResult(
            status=status,
            outcome=final_outcome,
            operation=plan.operation,
            root_id=plan.root_id,
            relative_path=plan.relative_path,
            verified=vrep.verified,
            side_effect_possible=True,
            backup_created=backup_rec is not None,
            backup_verified=bool(backup_rec and backup_rec.verified),
            atomic_replacement_completed=commit_out.committed,
            content_hash_match=vrep.content_hash_match,
            original_size_bytes=orig_sz,
            resulting_size_bytes=vrep.size_bytes if vrep.size_bytes is not None else res_sz,
            encoding=plan.encoding,
            newline_style=plan.newline_style.value,
            message=vrep.message,
            error_code=err_code,
            preview=plan.preview.to_dict(),
            backup_reference=backup_ref,
            receipt=receipt,
            warnings=vrep.warnings,
            extra=extra,
        )

    def preview_last_or_edit(self) -> dict[str, Any]:
        if self._last_preview is None:
            return {"has_preview": False, "message": "No edit preview computed in current session."}
        return {"has_preview": True, "preview": self._last_preview.to_public_dict()}

    def last_edit(self) -> dict[str, Any]:
        rec = self._receipts.last_receipt()
        return {
            "has_last_edit": rec is not None,
            "receipt": rec.to_dict() if rec else None,
            "receipt_count": len(self._receipts.list_receipts()),
            "backups": self._backup_mgr.inspect_capacity(),
        }

    @staticmethod
    def _log_op(
        *,
        op: TextOperation,
        root: str,
        outcome: str,
        orig_bytes: int,
        new_bytes: int,
        enc: str,
        duration_ms: float = 0.0,
    ) -> None:
        _TEXT_EDIT_LOGGER.info(
            "operation=%s root=%s outcome=%s orig_bytes=%s new_bytes=%s encoding=%s duration_ms=%s",
            op.value,
            root,
            outcome,
            orig_bytes,
            new_bytes,
            enc,
            duration_ms,
        )
