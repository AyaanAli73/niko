"""Same-filesystem exclusive temporary staging, fsync, conflict revalidation, and atomic commit."""

from __future__ import annotations

import os
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis_lite.tools.file_control.editing.content_version import (
    compute_sha256,
    revalidate_expected_version,
)
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import TextEditPlan, TextOperation
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.windows_backend import safe_rename_no_replace


def _is_cancelled(tok: Any) -> bool:
    if tok is None:
        return False
    if isinstance(tok, threading.Event):
        return tok.is_set()
    attr = getattr(tok, "is_cancelled", None)
    return bool(attr() if callable(attr) else attr)


@dataclass(frozen=True)
class AtomicCommitOutcome:
    committed: bool
    cancelled_after_commit: bool
    intended_sha256: str
    staged_bytes_len: int


def stage_temp_file_exclusively(
    *,
    parent_dir: Path,
    resulting_bytes: bytes,
) -> Path:
    """Create a unique temporary file exclusively inside parent_dir, write, fsync, and close."""
    try:
        fd, raw_path = tempfile.mkstemp(prefix=".jarvis_stage_", suffix=".tmp", dir=str(parent_dir))
    except OSError as exc:
        raise TextControlError(
            "TEMP_FILE_CREATION_FAILED",
            f"Could not allocate exclusive staging file: {type(exc).__name__}",
        ) from exc

    temp_path = Path(raw_path)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(resulting_bytes)
            fh.flush()
            os.fsync(fh.fileno())
    except OSError as exc:
        _safe_unlink_owned_temp(temp_path)
        raise TextControlError(
            "TEMP_FILE_CREATION_FAILED",
            f"Failed writing or flushing staging file: {type(exc).__name__}",
        ) from exc
    return temp_path


def verify_staged_file(
    *,
    temp_path: Path,
    expected_bytes: bytes,
) -> str:
    """Verify staged temporary file byte size and SHA-256 hash prior to publication."""
    expected_sha = compute_sha256(expected_bytes)
    try:
        st = os.lstat(temp_path)
        if int(st.st_size) != len(expected_bytes):
            raise TextControlError(
                "STAGED_CONTENT_VERIFICATION_FAILED",
                "Staged temporary file size mismatch.",
            )
        with open(temp_path, "rb") as fh:
            actual = fh.read(len(expected_bytes) + 1)
    except TextControlError:
        raise
    except OSError as exc:
        raise TextControlError(
            "STAGED_CONTENT_VERIFICATION_FAILED",
            f"Staged file verification read failed: {type(exc).__name__}",
        ) from exc

    if compute_sha256(actual) != expected_sha:
        raise TextControlError(
            "STAGED_CONTENT_VERIFICATION_FAILED",
            "Staged temporary file hash did not match planned payload.",
        )
    return expected_sha


def publish_staged_file(
    *,
    operation: TextOperation,
    temp_path: Path,
    target_path: Path,
) -> None:
    """Publish staged temporary file (no-replace for CREATE_TEXT; atomic os.replace for verified edits)."""
    if operation == TextOperation.CREATE_TEXT:
        try:
            safe_rename_no_replace(temp_path, target_path)
        except FileMutationError as exc:
            if exc.error_code == "DESTINATION_ALREADY_EXISTS":
                raise TextControlError(
                    "DESTINATION_ALREADY_EXISTS",
                    "Destination appeared before new text file publication; existing file preserved.",
                ) from exc
            raise TextControlError("ATOMIC_REPLACEMENT_FAILED", exc.message) from exc
    else:
        try:
            os.replace(temp_path, target_path)
        except OSError as exc:
            raise TextControlError(
                "ATOMIC_REPLACEMENT_FAILED",
                f"Atomic file replacement failed: {type(exc).__name__}",
            ) from exc


def _safe_unlink_owned_temp(temp_path: Path) -> None:
    try:
        if os.path.lexists(temp_path):
            os.unlink(temp_path)
    except OSError:
        pass


class AtomicTextWriter:
    """Executes staged, conflict-checked, verified atomic writes inside approved roots."""

    def execute_commit(
        self,
        *,
        plan: TextEditPlan,
        max_edit_bytes: int,
        deadline_monotonic: float,
        cancel_token: Any = None,
    ) -> AtomicCommitOutcome:
        if _is_cancelled(cancel_token):
            raise TextControlError("CANCELLED", "Text write cancelled before temporary staging.")
        if time.monotonic() >= deadline_monotonic:
            raise TextControlError("TEXT_TIMEOUT", "Operation deadline expired before staging.")

        temp_path = stage_temp_file_exclusively(
            parent_dir=plan.resolved_parent_path,
            resulting_bytes=plan.resulting_bytes,
        )
        committed = False
        try:
            if _is_cancelled(cancel_token):
                raise TextControlError("CANCELLED", "Text write cancelled during staging.")

            intended_sha = verify_staged_file(
                temp_path=temp_path,
                expected_bytes=plan.resulting_bytes,
            )

            # Immediate source version & collision revalidation right before commit boundary
            if plan.source_version is not None:
                revalidate_expected_version(
                    target_abs=plan.resolved_target_path,
                    parent_abs=plan.resolved_parent_path,
                    expected_version=plan.source_version,
                    max_bytes=max_edit_bytes,
                )
            elif os.path.lexists(plan.resolved_target_path):
                raise TextControlError(
                    "DESTINATION_ALREADY_EXISTS",
                    "Destination appeared before new-file publication; existing entry preserved.",
                )

            if _is_cancelled(cancel_token):
                raise TextControlError("CANCELLED", "Text write cancelled before commit.")
            if time.monotonic() >= deadline_monotonic:
                raise TextControlError("TEXT_TIMEOUT", "Operation deadline expired before commit.")

            try:
                publish_staged_file(
                    operation=plan.operation,
                    temp_path=temp_path,
                    target_path=plan.resolved_target_path,
                )
            except FileMutationError as exc:
                raise TextControlError(exc.error_code, exc.message, side_effect_possible=True) from exc
            committed = True
            cancelled_after = _is_cancelled(cancel_token)
            return AtomicCommitOutcome(
                committed=True,
                cancelled_after_commit=cancelled_after,
                intended_sha256=intended_sha,
                staged_bytes_len=len(plan.resulting_bytes),
            )
        finally:
            if not committed:
                _safe_unlink_owned_temp(temp_path)
