"""Bounded immutable PDF byte snapshot capture, %PDF- header checks, and live identity revalidation."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import DocumentTarget
from jarvis_lite.tools.file_control.mutations.destination_resolver import inspect_object_identity
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError


@dataclass(frozen=True)
class ImmutablePdfSnapshot:
    document_id: str
    raw_bytes: bytes
    size_bytes: int
    content_sha256: str
    pdf_header_version: str


def validate_pdf_header_bytes(raw_bytes: bytes) -> str:
    """Validate bounded leading bytes contain a genuine %PDF-1.x / %PDF-2.x signature."""
    head = raw_bytes[:1024]
    idx = head.find(b"%PDF-")
    if idx < 0:
        raise DocumentControlError(
            "INVALID_PDF_HEADER",
            "Target file does not contain a valid '%PDF-' binary signature (extension alone is insufficient).",
        )
    # Conservative parser policy: expect %PDF- at offset 0 (or within first 16 bytes whitespace)
    if idx > 16 or head[:idx].strip(b"\x00\t\r\n\f "):
        raise DocumentControlError(
            "INVALID_PDF_HEADER",
            "Target file has unexpected leading bytes before '%PDF-' header.",
        )
    ver_slice = head[idx : idx + 8]
    try:
        ver_str = ver_slice.decode("ascii", errors="strict")
    except UnicodeDecodeError as exc:
        raise DocumentControlError("INVALID_PDF_HEADER", "Malformed ASCII characters in PDF header.") from exc
    return ver_str.replace("%PDF-", "")


def read_immutable_pdf_snapshot(
    target: DocumentTarget,
    *,
    max_input_bytes: int,
) -> ImmutablePdfSnapshot:
    """Capture bounded immutable bytes via non-following open & revalidate file identity."""
    try:
        live_par, _ = inspect_object_identity(target.resolved_parent_path, expected_entry_type="directory")
        live_src, st = inspect_object_identity(target.resolved_target_path, expected_entry_type="file")
    except FileMutationError as exc:
        raise DocumentControlError("DOCUMENT_REFERENCE_STALE", exc.message) from exc

    if not target.parent_identity.matches_same_object(live_par) or not target.file_identity.matches_same_object(live_src):
        raise DocumentControlError(
            "DOCUMENT_CHANGED_SINCE_READ",
            f"Document '{target.relative_path}' or its folder changed after selection.",
        )

    if int(st.st_size) > max_input_bytes:
        raise DocumentControlError(
            "PDF_TOO_LARGE",
            f"PDF size ({st.st_size} bytes) exceeds maximum allowed inspection limit ({max_input_bytes} bytes).",
        )

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(str(target.resolved_target_path), flags)
    except OSError as exc:
        raise DocumentControlError("DOCUMENT_ACCESS_DENIED", f"Could not open validated PDF snapshot: {type(exc).__name__}") from exc

    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            buf = os.read(fd, 65536)
            if not buf:
                break
            total += len(buf)
            if total > max_input_bytes:
                raise DocumentControlError(
                    "PDF_TOO_LARGE",
                    f"PDF exceeded max_input_bytes ({max_input_bytes} bytes) while reading snapshot.",
                )
            chunks.append(buf)
    finally:
        os.close(fd)

    raw = b"".join(chunks)
    if not raw:
        raise DocumentControlError("INVALID_PDF_HEADER", "PDF file is empty (0 bytes).")

    hdr_ver = validate_pdf_header_bytes(raw)
    return ImmutablePdfSnapshot(
        document_id=target.document_id,
        raw_bytes=raw,
        size_bytes=len(raw),
        content_sha256=hashlib.sha256(raw).hexdigest(),
        pdf_header_version=hdr_ver,
    )


def verify_source_matches_snapshot(target: DocumentTarget, snapshot: ImmutablePdfSnapshot) -> bool:
    """Verify whether the live disk file still matches the captured snapshot bytes/identity."""
    try:
        live_src, st = inspect_object_identity(target.resolved_target_path, expected_entry_type="file")
        if not target.file_identity.matches_same_object(live_src) or int(st.st_size) != snapshot.size_bytes:
            return False
        raw = Path(target.resolved_target_path).read_bytes()
        return hashlib.sha256(raw).hexdigest() == snapshot.content_sha256
    except (OSError, FileMutationError):
        return False
