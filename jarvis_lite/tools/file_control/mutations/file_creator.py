"""Exclusive empty text/source file creation executor and post-creation verification."""

from __future__ import annotations

import threading
import time
from typing import Any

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
    verify_created_empty_file,
)
from jarvis_lite.tools.file_control.mutations.windows_backend import (
    safe_create_empty_file_exclusive,
)


def _cancelled(tok: Any) -> bool:
    if tok is None:
        return False
    if isinstance(tok, threading.Event):
        return tok.is_set()
    attr = getattr(tok, "is_cancelled", None)
    return bool(attr() if callable(attr) else attr)


def execute_empty_file_creation(
    *,
    preflight: MutationPreflightResult,
    deadline_monotonic: float,
    cancel_token: Any = None,
) -> tuple[MutationOutcome, MutationVerificationReport]:
    """Revalidate parent, enforce exclusive empty-file creation, and verify observed file & size."""
    assert preflight.operation == MutationOperation.CREATE_FILE
    assert preflight.resolved_root_path is not None
    assert preflight.resolved_parent_path is not None
    assert preflight.resolved_destination_path is not None

    if _cancelled(cancel_token):
        raise FileMutationError("CANCELLED", "File creation cancelled before execution.")
    if time.monotonic() >= deadline_monotonic:
        raise FileMutationError("MUTATION_TIMEOUT", "File creation deadline expired before execution.")

    live_parent_ident, _ = inspect_object_identity(preflight.resolved_parent_path, expected_entry_type="directory")
    if preflight.parent_identity and not preflight.parent_identity.matches_same_object(live_parent_ident):
        raise FileMutationError(
            "PARENT_IDENTITY_CHANGED",
            "Parent directory identity changed between preflight and execution; operation aborted.",
        )

    col = CollisionDetector.check_destination(
        parent_dir=preflight.resolved_parent_path,
        destination_path=preflight.resolved_destination_path,
        requested_name=preflight.validated_name,
    )
    if col.collision_detected:
        raise FileMutationError(
            col.error_code or "DESTINATION_ALREADY_EXISTS",
            col.reason or "Destination appeared before file creation.",
        )

    if _cancelled(cancel_token):
        raise FileMutationError("CANCELLED", "File creation cancelled immediately before creation.")

    safe_create_empty_file_exclusive(preflight.resolved_destination_path)

    if _cancelled(cancel_token):
        report = verify_created_empty_file(
            root_abs=preflight.resolved_root_path,
            destination=preflight.resolved_destination_path,
        )
        return MutationOutcome.CANCELLED_AFTER_MUTATION, report

    report = verify_created_empty_file(
        root_abs=preflight.resolved_root_path,
        destination=preflight.resolved_destination_path,
    )
    if report.verified:
        return MutationOutcome.FILE_CREATED_VERIFIED, report
    if report.verification_status == "PARTIAL":
        return MutationOutcome.PARTIAL_EXECUTION, report
    return MutationOutcome.MUTATION_SUBMITTED_UNVERIFIED, report
