"""Same-parent file & folder rename executor with identity revalidation and no-replace primitive."""

from __future__ import annotations

import threading
import time
from typing import Any

from jarvis_lite.config.schema import FilesMutationsConfig
from jarvis_lite.tools.file_control.mutations.collision_detector import CollisionDetector
from jarvis_lite.tools.file_control.mutations.destination_resolver import inspect_object_identity
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import (
    MutationOperation,
    MutationOutcome,
    MutationPreflightResult,
)
from jarvis_lite.tools.file_control.mutations.verification import (
    MutationVerificationReport,
    verify_renamed_entry,
)
from jarvis_lite.tools.file_control.mutations.windows_backend import safe_rename_no_replace


def _cancelled(tok: Any) -> bool:
    if tok is None:
        return False
    if isinstance(tok, threading.Event):
        return tok.is_set()
    attr = getattr(tok, "is_cancelled", None)
    return bool(attr() if callable(attr) else attr)


def execute_safe_rename(
    *,
    preflight: MutationPreflightResult,
    config: FilesMutationsConfig,
    deadline_monotonic: float,
    cancel_token: Any = None,
) -> tuple[MutationOutcome, MutationVerificationReport]:
    """Revalidate source & parent identities, enforce no-replace Windows rename, and verify destination."""
    assert preflight.operation in {MutationOperation.RENAME_FILE, MutationOperation.RENAME_FOLDER}
    assert preflight.resolved_root_path is not None
    assert preflight.resolved_parent_path is not None
    assert preflight.resolved_source_path is not None
    assert preflight.resolved_destination_path is not None
    assert preflight.source_identity is not None

    expected_type = "directory" if preflight.operation == MutationOperation.RENAME_FOLDER else "file"

    if _cancelled(cancel_token):
        raise FileMutationError("CANCELLED", "Rename operation cancelled before execution.")
    if time.monotonic() >= deadline_monotonic:
        raise FileMutationError("MUTATION_TIMEOUT", "Rename deadline expired before execution.")

    if config.require_identity_revalidation:
        live_parent, _ = inspect_object_identity(preflight.resolved_parent_path, expected_entry_type="directory")
        if preflight.parent_identity and not preflight.parent_identity.matches_same_object(live_parent):
            raise FileMutationError(
                "PARENT_IDENTITY_CHANGED",
                "Parent directory identity changed after preflight; rename aborted.",
            )
        live_source, _ = inspect_object_identity(preflight.resolved_source_path, expected_entry_type=expected_type)
        if not preflight.source_identity.matches_same_object(live_source):
            raise FileMutationError(
                "SOURCE_IDENTITY_CHANGED",
                "Source object identity changed after preflight; rename aborted.",
            )

    col = CollisionDetector.check_destination(
        parent_dir=preflight.resolved_parent_path,
        destination_path=preflight.resolved_destination_path,
        requested_name=preflight.validated_name,
        source_path=preflight.resolved_source_path,
        allow_case_only_same_source=config.allow_case_only_rename,
    )
    if col.collision_detected:
        raise FileMutationError(
            col.error_code or "DESTINATION_COLLISION",
            col.reason or "Destination occupied prior to rename.",
        )

    if _cancelled(cancel_token):
        raise FileMutationError("CANCELLED", "Rename cancelled immediately before submission.")

    safe_rename_no_replace(preflight.resolved_source_path, preflight.resolved_destination_path)

    if _cancelled(cancel_token):
        report = verify_renamed_entry(
            root_abs=preflight.resolved_root_path,
            source_path=preflight.resolved_source_path,
            destination=preflight.resolved_destination_path,
            expected_entry_type=expected_type,
            source_identity_before=preflight.source_identity,
        )
        return MutationOutcome.CANCELLED_AFTER_MUTATION, report

    report = verify_renamed_entry(
        root_abs=preflight.resolved_root_path,
        source_path=preflight.resolved_source_path,
        destination=preflight.resolved_destination_path,
        expected_entry_type=expected_type,
        source_identity_before=preflight.source_identity,
    )
    if report.verified:
        ok_outcome = (
            MutationOutcome.FOLDER_RENAMED_VERIFIED
            if preflight.operation == MutationOperation.RENAME_FOLDER
            else MutationOutcome.FILE_RENAMED_VERIFIED
        )
        return ok_outcome, report
    if report.verification_status == "PARTIAL":
        return MutationOutcome.PARTIAL_EXECUTION, report
    return MutationOutcome.MUTATION_SUBMITTED_UNVERIFIED, report
