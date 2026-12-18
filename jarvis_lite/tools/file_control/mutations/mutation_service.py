"""Centralized FileMutationService orchestrating preflight, confirmation, serialization, verification, and receipts."""

from __future__ import annotations

import logging
import os
import shutil
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.errors import ToolPermissionError
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import FileSearchMatch, FileSearchSummary, SortOrder
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.file_creator import execute_empty_file_creation
from jarvis_lite.tools.file_control.mutations.folder_creator import execute_folder_creation
from jarvis_lite.tools.file_control.mutations.models import (
    MutationOperation,
    MutationOutcome,
    MutationPreflightResult,
    MutationReceipt,
)
from jarvis_lite.tools.file_control.mutations.mutation_receipt import MutationReceiptStore
from jarvis_lite.tools.file_control.mutations.preflight import (
    run_creation_preflight,
    run_rename_preflight,
)
from jarvis_lite.tools.file_control.mutations.rename_service import execute_safe_rename
from jarvis_lite.tools.file_control.path_validator import is_within_root, validate_raw_path_syntax
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from jarvis_lite.tools.file_control.search_service import FileSearchService
from jarvis_lite.tools.file_control.verification import verify_live_target

_MUTATION_LOGGER = logging.getLogger("jarvis_lite.files.mutations")


@dataclass(frozen=True)
class MutationExecutionResult:
    """Typed outcome returned by FileMutationService."""

    status: str  # OK, FAILED, NEEDS_CONFIRMATION, CANCELLED
    outcome: MutationOutcome
    operation: MutationOperation
    root_id: str | None
    relative_path: str | None
    entry_type: str | None
    exists: bool
    destination_collision: bool
    existing_entry_replaced: bool
    verified: bool
    side_effect_possible: bool
    message: str
    error_code: str | None = None
    confirmation_reference: str | None = None
    preflight: dict[str, Any] | None = None
    receipt: MutationReceipt | None = None
    warnings: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    def to_observed_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "operation": self.operation.value,
            "root": self.root_id,
            "relative_path": self.relative_path,
            "entry_type": self.entry_type,
            "exists": self.exists,
            "destination_collision": self.destination_collision,
            "existing_entry_replaced": self.existing_entry_replaced,
            "verified": self.verified,
            "side_effect_possible": self.side_effect_possible,
        }
        if self.preflight is not None:
            payload["preflight"] = self.preflight
        if self.receipt is not None:
            payload["receipt"] = self.receipt.to_dict()
        if self.confirmation_reference:
            payload["confirmation_reference"] = self.confirmation_reference
        if self.extra:
            payload.update(self.extra)
        return payload


class FileMutationService:
    """Thread-serialized, verification-backed service for Part 4.2 filesystem mutations."""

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
        self._op_lock = threading.Lock()
        self._receipts = MutationReceiptStore(
            session_id=session_id,
            max_receipts=config.mutations.receipt_limit,
        )

    @property
    def confirmation_coordinator(self) -> ToolConfirmationCoordinator:
        return self._confirmation

    @property
    def receipt_store(self) -> MutationReceiptStore:
        return self._receipts

    def set_session_id(self, session_id: str) -> None:
        if session_id and session_id != self._session_id:
            self._session_id = session_id
            self._receipts.set_session_id(session_id)

    def _check_storage_ready(self, parent_dir: Path) -> None:
        """Verify target volume is mounted and has at least minimal metadata headroom."""
        try:
            usage = shutil.disk_usage(parent_dir)
            if usage.free < 65536:  # < 64 KiB leaves virtually no safe metadata space
                raise FileMutationError(
                    "STORAGE_INSUFFICIENT",
                    f"Target volume has only {usage.free} bytes free.",
                )
        except OSError as exc:
            raise FileMutationError(
                "STORAGE_INSUFFICIENT",
                f"Target storage volume could not be inspected: {type(exc).__name__}",
            ) from exc

    def _build_confirmation_identity(self, preflight: MutationPreflightResult) -> str:
        src_part = (
            f"{preflight.source_identity.device_id}:{preflight.source_identity.file_index}"
            if preflight.source_identity
            else "none"
        )
        par_part = (
            f"{preflight.parent_identity.device_id}:{preflight.parent_identity.file_index}"
            if preflight.parent_identity
            else "none"
        )
        return (
            f"{preflight.root_id}:{preflight.source_reference or preflight.normalized_relative_destination}"
            f"->{preflight.validated_name}|src={src_part}|par={par_part}"
        )

    def _resolve_root_from_full_path(self, full_path_str: str) -> tuple[str, str, str]:
        """Map an explicit full path strictly into an approved root (parent_rel, name)."""
        cleaned = validate_raw_path_syntax(full_path_str, allow_relative=True)
        cand_path = Path(cleaned)
        if not cand_path.is_absolute():
            raise FileMutationError(
                "PATH_OUTSIDE_APPROVED_ROOT",
                "Destination path must be absolute or specify an approved root explicitly.",
            )
        dest_abs = Path(os.path.abspath(str(cand_path)))
        roots = self._root_registry.list_roots()

        matched_root = None
        for r in roots:
            if r.resolved_path is not None and is_within_root(dest_abs, Path(os.path.abspath(str(r.resolved_path)))):
                matched_root = r
                break

        if matched_root is None or matched_root.resolved_path is None:
            raise FileMutationError(
                "PATH_OUTSIDE_APPROVED_ROOT",
                "Requested path is outside all currently approved directories.",
            )

        root_abs = Path(os.path.abspath(str(matched_root.resolved_path)))
        if os.path.normcase(str(dest_abs)) == os.path.normcase(str(root_abs)):
            raise FileMutationError(
                "ROOT_MUTATION_FORBIDDEN",
                "Approved root directory itself cannot be created or renamed.",
            )
        parent_abs = dest_abs.parent
        rel_parent = "" if os.path.normcase(str(parent_abs)) == os.path.normcase(str(root_abs)) else os.path.relpath(str(parent_abs), str(root_abs))
        return matched_root.root_id, rel_parent, dest_abs.name

    def create_folder(
        self,
        *,
        request_id: str = "req",
        root: str | None = None,
        relative_parent: str = "",
        name: str | None = None,
        path: str | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
    ) -> MutationExecutionResult:
        t0 = time.monotonic()
        if path and not root and not name:
            root, relative_parent, name = self._resolve_root_from_full_path(path)
        if not root or not name:
            raise FileMutationError(
                "INVALID_FILENAME",
                "Specify an approved root and folder name (or a full approved destination path).",
            )

        return self._execute_creation(
            request_id=request_id,
            operation=MutationOperation.CREATE_FOLDER,
            root_name=root,
            relative_parent=relative_parent,
            name=name,
            dry_run=dry_run,
            cancel_token=cancel_token,
            timeout_seconds=timeout_seconds,
            t0=t0,
        )

    def create_file(
        self,
        *,
        request_id: str = "req",
        root: str | None = None,
        relative_parent: str = "",
        name: str | None = None,
        path: str | None = None,
        default_text_extension: str | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
    ) -> MutationExecutionResult:
        t0 = time.monotonic()
        if path and not root and not name:
            root, relative_parent, name = self._resolve_root_from_full_path(path)
        if not root or not name:
            raise FileMutationError(
                "INVALID_FILENAME",
                "Specify an approved root and filename (or a full approved destination path).",
            )

        return self._execute_creation(
            request_id=request_id,
            operation=MutationOperation.CREATE_FILE,
            root_name=root,
            relative_parent=relative_parent,
            name=name,
            default_text_extension=default_text_extension,
            dry_run=dry_run,
            cancel_token=cancel_token,
            timeout_seconds=timeout_seconds,
            t0=t0,
        )

    def _execute_creation(
        self,
        *,
        request_id: str,
        operation: MutationOperation,
        root_name: str,
        relative_parent: str,
        name: str,
        default_text_extension: str | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
        t0: float,
    ) -> MutationExecutionResult:
        with self._op_lock:
            pre = run_creation_preflight(
                request_id=request_id,
                operation=operation,
                root_name=root_name,
                relative_parent=relative_parent,
                name=name,
                files_config=self._config,
                root_registry=self._root_registry,
                project_root=self._project_root,
                default_text_extension=default_text_extension,
            )

            if pre.collision_detected or not pre.eligible:
                return MutationExecutionResult(
                    status="FAILED",
                    outcome=MutationOutcome.DESTINATION_COLLISION,
                    operation=operation,
                    root_id=pre.root_id,
                    relative_path=pre.normalized_relative_destination,
                    entry_type=None,
                    exists=True,
                    destination_collision=True,
                    existing_entry_replaced=False,
                    verified=False,
                    side_effect_possible=False,
                    message=pre.message,
                    error_code=pre.error_code or "DESTINATION_ALREADY_EXISTS",
                    preflight=pre.to_public_dict(),
                )

            if dry_run:
                return MutationExecutionResult(
                    status="OK",
                    outcome=MutationOutcome.DRY_RUN_COMPLETED,
                    operation=operation,
                    root_id=pre.root_id,
                    relative_path=pre.normalized_relative_destination,
                    entry_type="directory" if operation == MutationOperation.CREATE_FOLDER else "file",
                    exists=False,
                    destination_collision=False,
                    existing_entry_replaced=False,
                    verified=False,
                    side_effect_possible=False,
                    message=f"Dry-run validated: {pre.root_id}/{pre.normalized_relative_destination} (no disk writes performed).",
                    preflight=pre.to_public_dict(),
                )

            assert pre.resolved_parent_path is not None
            self._check_storage_ready(pre.resolved_parent_path)

            op_timeout = min(
                float(timeout_seconds or self._config.mutations.operation_timeout_seconds),
                float(self._config.mutations.max_operation_timeout_seconds),
            )
            deadline = time.monotonic() + max(0.5, op_timeout)

            try:
                if operation == MutationOperation.CREATE_FOLDER:
                    outcome, report = execute_folder_creation(
                        preflight=pre,
                        deadline_monotonic=deadline,
                        cancel_token=cancel_token,
                    )
                else:
                    outcome, report = execute_empty_file_creation(
                        preflight=pre,
                        deadline_monotonic=deadline,
                        cancel_token=cancel_token,
                    )
            except FileMutationError as exc:
                self._log_mutation(operation=operation, root=pre.root_id, outcome=exc.error_code, t0=t0)
                raise

            self._search_service.snapshot_store.invalidate_after_mutation(
                root_id=pre.root_id,
                affected_relative_paths=(pre.normalized_relative_destination,),
                is_directory_rename=False,
            )

            receipt = self._receipts.record(
                request_id=request_id,
                operation=operation,
                root_id=pre.root_id,
                source_relative_path=None,
                destination_relative_path=pre.normalized_relative_destination,
                source_identity_before=None,
                destination_identity_after=report.destination_identity,
                mutation_submitted=True,
                verification_status=report.verification_status,
                side_effect_possible=True,
                warnings=report.warnings,
            )
            self._log_mutation(operation=operation, root=pre.root_id, outcome=outcome.value, t0=t0)

            status = "CANCELLED" if outcome == MutationOutcome.CANCELLED_AFTER_MUTATION else "OK"
            return MutationExecutionResult(
                status=status,
                outcome=outcome,
                operation=operation,
                root_id=pre.root_id,
                relative_path=pre.normalized_relative_destination,
                entry_type=report.observed_entry_type,
                exists=report.destination_exists,
                destination_collision=False,
                existing_entry_replaced=False,
                verified=report.verified,
                side_effect_possible=True,
                message=report.message,
                error_code="CANCELLED" if outcome == MutationOutcome.CANCELLED_AFTER_MUTATION else (None if report.verified else "MUTATION_UNVERIFIED"),
                preflight=pre.to_public_dict(),
                receipt=receipt,
                warnings=report.warnings,
                extra={"size_bytes": report.observed_size_bytes} if report.observed_size_bytes is not None else {},
            )

    def rename(
        self,
        *,
        request_id: str = "req",
        expected_entry_type: str,
        new_name: str,
        root: str | None = None,
        source_relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        dry_run: bool = False,
        confirmation_reference: str | None = None,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
    ) -> MutationExecutionResult:
        t0 = time.monotonic()
        operation = (
            MutationOperation.RENAME_FOLDER
            if expected_entry_type == "directory"
            else MutationOperation.RENAME_FILE
        )

        with self._op_lock:
            resolved_root, resolved_rel, source_ref_label = self._resolve_rename_input(
                root=root,
                source_relative_path=source_relative_path,
                index=index,
                snapshot_id=snapshot_id,
                expected_entry_type=expected_entry_type,
            )

            pre = run_rename_preflight(
                request_id=request_id,
                operation=operation,
                root_name=resolved_root,
                source_relative_path=resolved_rel,
                source_reference=source_ref_label,
                new_name=new_name,
                expected_entry_type=expected_entry_type,
                files_config=self._config,
                root_registry=self._root_registry,
                project_root=self._project_root,
            )

            if pre.collision_detected or not pre.eligible:
                return MutationExecutionResult(
                    status="FAILED",
                    outcome=MutationOutcome.DESTINATION_COLLISION,
                    operation=operation,
                    root_id=pre.root_id,
                    relative_path=pre.normalized_relative_destination,
                    entry_type=expected_entry_type,
                    exists=True,
                    destination_collision=True,
                    existing_entry_replaced=False,
                    verified=False,
                    side_effect_possible=False,
                    message=pre.message,
                    error_code=pre.error_code or "DESTINATION_COLLISION",
                    preflight=pre.to_public_dict(),
                    warnings=pre.warnings,
                )

            if dry_run:
                return MutationExecutionResult(
                    status="OK",
                    outcome=MutationOutcome.DRY_RUN_COMPLETED,
                    operation=operation,
                    root_id=pre.root_id,
                    relative_path=pre.normalized_relative_destination,
                    entry_type=expected_entry_type,
                    exists=False,
                    destination_collision=False,
                    existing_entry_replaced=False,
                    verified=False,
                    side_effect_possible=False,
                    message=(
                        f"Dry-run validated: would rename {pre.root_id}/{resolved_rel} "
                        f"-> {pre.normalized_relative_destination} (confirmation_required={pre.confirmation_required})."
                    ),
                    preflight=pre.to_public_dict(),
                    warnings=pre.warnings,
                )

            # Enforce bound ToolConfirmationCoordinator check when policy requires confirmation
            canonical_conf_args = {
                "root": pre.root_id,
                "source_relative_path": resolved_rel,
                "new_name": pre.validated_name,
                "expected_entry_type": expected_entry_type,
            }
            target_identity = self._build_confirmation_identity(pre)
            tool_id = "files.rename_folder" if expected_entry_type == "directory" else "files.rename_file"

            if pre.confirmation_required:
                if not confirmation_reference:
                    challenge = self._confirmation.issue(
                        session_id=self._session_id,
                        tool_id=tool_id,
                        arguments=canonical_conf_args,
                        target_identity=target_identity,
                        scope="file_mutation",
                    )
                    return MutationExecutionResult(
                        status="NEEDS_CONFIRMATION",
                        outcome=MutationOutcome.CONFIRMATION_REQUIRED,
                        operation=operation,
                        root_id=pre.root_id,
                        relative_path=pre.normalized_relative_destination,
                        entry_type=expected_entry_type,
                        exists=False,
                        destination_collision=False,
                        existing_entry_replaced=False,
                        verified=False,
                        side_effect_possible=False,
                        confirmation_reference=challenge.confirmation_id,
                        error_code="CONFIRMATION_REQUIRED",
                        message=(
                            f"Sir, {pre.root_id}/{resolved_rel} ko '{pre.validated_name}' naam se rename karne se pehle aapki confirmation chahiye."
                        ),
                        preflight=pre.to_public_dict(),
                        warnings=pre.warnings,
                    )

                try:
                    self._confirmation.verify_and_consume(
                        confirmation_id=confirmation_reference,
                        session_id=self._session_id,
                        tool_id=tool_id,
                        arguments=canonical_conf_args,
                        target_identity=target_identity,
                    )
                except ToolPermissionError as exc:
                    raise FileMutationError(exc.error_code, str(exc)) from exc

            op_timeout = min(
                float(timeout_seconds or self._config.mutations.operation_timeout_seconds),
                float(self._config.mutations.max_operation_timeout_seconds),
            )
            deadline = time.monotonic() + max(0.5, op_timeout)

            outcome, report = execute_safe_rename(
                preflight=pre,
                config=self._config.mutations,
                deadline_monotonic=deadline,
                cancel_token=cancel_token,
            )

            self._search_service.snapshot_store.invalidate_after_mutation(
                root_id=pre.root_id,
                affected_relative_paths=(resolved_rel, pre.normalized_relative_destination),
                is_directory_rename=(expected_entry_type == "directory"),
            )

            receipt = self._receipts.record(
                request_id=request_id,
                operation=operation,
                root_id=pre.root_id,
                source_relative_path=resolved_rel,
                destination_relative_path=pre.normalized_relative_destination,
                source_identity_before=pre.source_identity,
                destination_identity_after=report.destination_identity,
                mutation_submitted=True,
                verification_status=report.verification_status,
                side_effect_possible=True,
                warnings=report.warnings,
            )
            self._log_mutation(operation=operation, root=pre.root_id, outcome=outcome.value, t0=t0)

            status = "CANCELLED" if outcome == MutationOutcome.CANCELLED_AFTER_MUTATION else "OK"
            return MutationExecutionResult(
                status=status,
                outcome=outcome,
                operation=operation,
                root_id=pre.root_id,
                relative_path=pre.normalized_relative_destination,
                entry_type=report.observed_entry_type,
                exists=report.destination_exists,
                destination_collision=False,
                existing_entry_replaced=False,
                verified=report.verified,
                side_effect_possible=True,
                message=report.message,
                error_code="CANCELLED" if outcome == MutationOutcome.CANCELLED_AFTER_MUTATION else (None if report.verified else "MUTATION_UNVERIFIED"),
                preflight=pre.to_public_dict(),
                receipt=receipt,
                warnings=pre.warnings + report.warnings,
                extra={
                    "source_relative_path": resolved_rel,
                    "source_removed": report.source_removed,
                    "identity_matched": report.identity_matched,
                },
            )

    def _resolve_rename_input(
        self,
        *,
        root: str | None,
        source_relative_path: str | None,
        index: int | None,
        snapshot_id: str | None,
        expected_entry_type: str,
    ) -> tuple[str, str, str]:
        has_index = index is not None
        has_rel = bool(source_relative_path and source_relative_path.strip())
        if has_index and has_rel:
            raise FileMutationError(
                "INVALID_FILENAME",
                "Specify either a snapshot 'index' OR 'source_relative_path', not both.",
            )

        if has_index:
            assert index is not None
            try:
                _, cached = self._search_service.snapshot_store.resolve_index(index, snapshot_id=snapshot_id)
                all_roots = [r for r in self._root_registry.list_roots() if r.is_searchable]
                live = verify_live_target(
                    target_path=Path(cached.full_path),
                    approved_roots=all_roots,
                    config=self._config,
                    project_root=self._project_root,
                    snapshot_match=cached,
                )
            except FileControlError as exc:
                mapped = "FILE_REFERENCE_STALE" if exc.error_code in {"FILE_REFERENCE_STALE", "SEARCH_SNAPSHOT_EXPIRED"} else "SOURCE_NOT_FOUND"
                raise FileMutationError(mapped, exc.message) from exc

            if live.entry_type != expected_entry_type:
                raise FileMutationError(
                    "SOURCE_TYPE_MISMATCH",
                    f"Selected snapshot item {index} is a {live.entry_type}, expected {expected_entry_type}.",
                )
            return live.root_id, live.relative_path, f"snapshot:{index}"

        if not has_rel:
            raise FileMutationError(
                "SOURCE_NOT_FOUND",
                "Specify a valid source path (with root) or a snapshot index from your recent search.",
            )

        assert source_relative_path is not None
        if root and root.strip():
            return root.strip(), source_relative_path.strip(), f"path:{source_relative_path.strip()}"

        # Bounded disambiguation across approved roots ONLY if no ambiguous matches exist
        all_roots = [r for r in self._root_registry.list_roots() if r.is_searchable and r.resolved_path is not None]
        if not all_roots:
            raise FileMutationError("FILE_WRITE_PERMISSION_DENIED", "No approved roots are available.")
        matches: list[tuple[str, str]] = []
        raw_rel = source_relative_path.strip()
        for ar in all_roots:
            assert ar.resolved_path is not None
            cand = ar.resolved_path / raw_rel
            if is_within_root(cand, ar.resolved_path) and os.path.lexists(cand):
                matches.append((ar.root_id, raw_rel))

        # Also check filename-only search inside approved roots if no exact top-level relative match
        if not matches and "/" not in raw_rel and "\\" not in raw_rel:
            summary: FileSearchSummary = self._search_service.find(
                __import__("jarvis_lite.tools.file_control.models", fromlist=["FileSearchRequest"]).FileSearchRequest(
                    query=raw_rel,
                    sort_by=SortOrder.RELEVANCE,
                    limit=5,
                )
            )
            exact_hits: list[FileSearchMatch] = [
                m for m in summary.matches if m.name.casefold() == raw_rel.casefold() and m.entry_type == expected_entry_type
            ]
            if len(exact_hits) == 1:
                return exact_hits[0].root_id, exact_hits[0].relative_path, f"resolved:{raw_rel}"
            if len(exact_hits) > 1:
                raise FileMutationError(
                    "MUTATION_AMBIGUOUS",
                    f"Multiple matching {expected_entry_type} entries named '{raw_rel}' were found across roots; please select one explicitly.",
                    details={"candidates": [f"{m.root_id}/{m.relative_path}" for m in exact_hits]},
                )

        if len(matches) == 1:
            return matches[0][0], matches[0][1], f"path:{matches[0][1]}"
        if len(matches) > 1:
            raise FileMutationError(
                "MUTATION_AMBIGUOUS",
                f"Multiple approved roots contain '{raw_rel}'; specify which root to rename in.",
                details={"candidate_roots": [m[0] for m in matches]},
            )
        raise FileMutationError(
            "SOURCE_NOT_FOUND",
            f"Source {expected_entry_type} '{raw_rel}' could not be found inside approved roots.",
        )

    def inspect_mutation(
        self,
        *,
        operation: str,
        root: str,
        name_or_new_name: str,
        relative_parent: str = "",
        source_relative_path: str | None = None,
    ) -> dict[str, Any]:
        """Read-only dry-run preflight inspection without executing or mutating anything."""
        op = MutationOperation(operation)
        if op in {MutationOperation.CREATE_FOLDER, MutationOperation.CREATE_FILE}:
            pre = run_creation_preflight(
                request_id="inspect",
                operation=op,
                root_name=root,
                relative_parent=relative_parent,
                name=name_or_new_name,
                files_config=self._config,
                root_registry=self._root_registry,
                project_root=self._project_root,
            )
        else:
            if not source_relative_path:
                raise FileMutationError("SOURCE_NOT_FOUND", "source_relative_path is required to inspect rename preflight.")
            pre = run_rename_preflight(
                request_id="inspect",
                operation=op,
                root_name=root,
                source_relative_path=source_relative_path,
                source_reference=f"path:{source_relative_path}",
                new_name=name_or_new_name,
                expected_entry_type="directory" if op == MutationOperation.RENAME_FOLDER else "file",
                files_config=self._config,
                root_registry=self._root_registry,
                project_root=self._project_root,
            )
        return pre.to_public_dict()

    def last_mutation(self) -> dict[str, Any]:
        last = self._receipts.last_receipt()
        return {
            "has_last_mutation": last is not None,
            "receipt": last.to_dict() if last else None,
            "session_receipt_count": len(self._receipts.list_receipts()),
        }

    def get_capabilities(self) -> dict[str, Any]:
        roots = self._root_registry.list_roots()
        root_caps = []
        for r in roots:
            rcfg = self._config.roots.get(r.root_id)
            root_caps.append(
                {
                    "root_id": r.root_id,
                    "approval_state": r.approval_state.value,
                    "searchable": r.is_searchable,
                    "allow_create_folder": bool(rcfg and rcfg.allow_create_folder and r.is_searchable),
                    "allow_create_file": bool(rcfg and rcfg.allow_create_file and r.is_searchable),
                    "allow_rename_file": bool(rcfg and rcfg.allow_rename_file and r.is_searchable),
                    "allow_rename_folder": bool(rcfg and rcfg.allow_rename_folder and r.is_searchable),
                }
            )
        return {
            "files_enabled": self._config.enabled,
            "mutations_enabled": self._config.mutations.enabled,
            "policies": asdict(self._config.mutations),
            "roots": root_caps,
            "supported_operations": [op.value for op in MutationOperation],
            "prohibited_operations": [
                "delete_file",
                "delete_folder",
                "overwrite_existing",
                "truncate_existing",
                "cross_directory_move",
                "copy_file",
                "arbitrary_content_write",
            ],
        }

    @staticmethod
    def _log_mutation(*, operation: MutationOperation, root: str, outcome: str, t0: float) -> None:
        ms = round((time.monotonic() - t0) * 1000.0, 2)
        _MUTATION_LOGGER.info(
            "operation=%s root=%s outcome=%s duration_ms=%s",
            operation.value,
            root,
            outcome,
            ms,
        )
