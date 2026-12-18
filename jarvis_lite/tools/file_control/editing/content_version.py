"""Content-version tracking and external modification detection via SHA-256 + object identity."""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timezone
from pathlib import Path

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import (
    NewlineStyle,
    TextContentVersion,
)
from jarvis_lite.tools.file_control.mutations.destination_resolver import inspect_object_identity
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.models import FileObjectIdentity


def compute_sha256(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


def build_content_version(
    *,
    root_id: str,
    relative_path: str,
    file_identity: FileObjectIdentity,
    parent_identity: FileObjectIdentity,
    raw_bytes: bytes,
    modified_at_ns: int | None,
    encoding: str,
    bom_present: bool,
    newline_style: NewlineStyle,
    ends_with_newline: bool,
    ttl_seconds: float = 300.0,
) -> TextContentVersion:
    now_m = time.monotonic()
    sha256 = compute_sha256(raw_bytes)
    fp_raw = f"{sha256}:{file_identity.device_id}:{file_identity.file_index}:{modified_at_ns}:{len(raw_bytes)}"
    version_id = hashlib.sha256(fp_raw.encode("utf-8")).hexdigest()[:16]
    return TextContentVersion(
        version_id=version_id,
        root_id=root_id,
        relative_path=relative_path,
        file_identity=file_identity,
        parent_identity=parent_identity,
        size_bytes=len(raw_bytes),
        modified_at_ns=modified_at_ns,
        content_sha256=sha256,
        encoding=encoding,
        bom_present=bom_present,
        newline_style=newline_style,
        ends_with_newline=ends_with_newline,
        observed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        expires_at=now_m + max(10.0, float(ttl_seconds)),
    )


def revalidate_expected_version(
    *,
    target_abs: Path,
    parent_abs: Path,
    expected_version: TextContentVersion,
    max_bytes: int,
) -> bytes:
    """Re-verify parent identity, source identity, and live SHA-256 bytes before replacement."""
    if time.monotonic() > expected_version.expires_at:
        raise TextControlError(
            "TEXT_CONTENT_VERSION_STALE",
            "Observed text content version expired; re-read the file before editing.",
        )

    try:
        live_par, _ = inspect_object_identity(parent_abs, expected_entry_type="directory")
        live_src, st = inspect_object_identity(target_abs, expected_entry_type="file")
    except FileMutationError as exc:
        mapped = {
            "SOURCE_NOT_FOUND": "SOURCE_NOT_FOUND",
            "REPARSE_POINT_REJECTED": "REPARSE_POINT_REJECTED",
        }.get(exc.error_code, "TEXT_CONTENT_CONFLICT")
        raise TextControlError(mapped, exc.message) from exc

    if not expected_version.parent_identity.matches_same_object(live_par):
        raise TextControlError(
            "TEXT_CONTENT_CONFLICT",
            "Parent directory identity changed after preflight; edit aborted.",
        )
    if not expected_version.file_identity.matches_same_object(live_src):
        raise TextControlError(
            "TEXT_CONTENT_CONFLICT",
            "Source file was replaced or renamed externally; edit aborted.",
        )
    if int(st.st_size) > max_bytes:
        raise TextControlError("TEXT_FILE_TOO_LARGE", "Target file grew beyond editable size limit.")

    try:
        with open(target_abs, "rb") as fh:
            live_bytes = fh.read(max_bytes + 1)
    except OSError as exc:
        raise TextControlError("FILE_SHARING_VIOLATION", f"Cannot re-read target before commit: {type(exc).__name__}") from exc

    if len(live_bytes) > max_bytes:
        raise TextControlError("TEXT_FILE_TOO_LARGE", "Target file exceeds maximum editable limit.")

    if compute_sha256(live_bytes) != expected_version.content_sha256:
        raise TextControlError(
            "TEXT_CONTENT_CONFLICT",
            "File content was modified externally after reading/preview; overwrite prevented.",
        )

    return live_bytes
