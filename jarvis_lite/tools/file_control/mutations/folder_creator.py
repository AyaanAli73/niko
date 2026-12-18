"""Exclusive directory creation executor and post-creation identity verification."""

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
    verify_created_directory,
)
from jarvis_lite.tools.file_control.mutations.windows_backend import safe_mkdir_exclusive


def _cancelled(tok: Any) -> bool:
    if tok is None:
        return False
    if isinstance(tok, threading.Event):
        return tok.is_set()
    attr = getattr(tok, "is_cancelled", None)
    return bool(attr() if callable(attr) else attr)


def execute_folder_creation(
    *,
    preflight: MutationPreflightResult,
    deadline_monotonic: float,
    cancel_token: Any = None,
) -> tuple[MutationOutcome, MutationVerificationReport]:
    """Revalidate parent identity, check collision & cancellation, create exclusively, and verify."""
    assert preflight.operation == MutationOperation.CREATE_FOLDER
    assert preflight.resolved_root_path is not None
    assert preflight.resolved_parent_path is not None
    assert preflight.resolved_destination_path is not None

    if _cancelled(cancel_token):
        raise FileMutationError("CANCELLED", "Folder creation cancelled before execution.")
    if time.monotonic() >= deadline_monotonic:
        raise FileMutationError("MUTATION_TIMEOUT", "Folder creation deadline expired before execution.")

    # Revalidate parent object identity immediately prior to mutation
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
            col.reason or "Destination appeared before creation.",
        )

    if _cancelled(cancel_token):
        raise FileMutationError("CANCELLED", "Folder creation cancelled immediately before creation.")

    safe_mkdir_exclusive(preflight.resolved_destination_path)

    # Creation succeeded at OS level! From here onward side_effect_possible=True.
    if _cancelled(cancel_token):
        report = verify_created_directory(
            root_abs=preflight.resolved_root_path,
            destination=preflight.resolved_destination_path,
        )
        return MutationOutcome.CANCELLED_AFTER_MUTATION, report

    report = verify_created_directory(
        root_abs=preflight.resolved_root_path,
        destination=preflight.resolved_destination_path,
    )
    if report.verified:
        return MutationOutcome.FOLDER_CREATED_VERIFIED, report
    if report.verification_status == "PARTIAL":
        return MutationOutcome.PARTIAL_EXECUTION, report
    return MutationOutcome.MUTATION_SUBMITTED_UNVERIFIED, report
