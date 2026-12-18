"""Post-write read-back content & SHA-256 verification inside approved roots."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.tools.file_control.editing.content_version import (
    build_content_version,
    compute_sha256,
)
from jarvis_lite.tools.file_control.editing.encoding import detect_and_decode_bytes
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import NewlineStyle, TextContentVersion
from jarvis_lite.tools.file_control.editing.newline_policy import detect_newline_style
from jarvis_lite.tools.file_control.mutations.models import FileObjectIdentity
from jarvis_lite.tools.file_control.path_validator import is_within_root
from jarvis_lite.tools.file_control.reparse_guard import inspect_path_reparse_state


@dataclass(frozen=True)
class PostWriteVerificationReport:
    verified: bool
    verification_status: str  # VERIFIED, UNVERIFIED, PARTIAL
    content_hash_match: bool
    size_bytes: int | None
    destination_version: TextContentVersion | None
    warnings: tuple[str, ...]
    message: str


def verify_written_text_file(
    *,
    root_id: str,
    root_abs: Path,
    relative_path: str,
    target_abs: Path,
    parent_abs: Path,
    expected_bytes: bytes,
    expected_sha256: str,
    max_result_bytes: int,
) -> PostWriteVerificationReport:
    """Re-inspect written file via non-following lstat and verify actual bytes against SHA-256."""
    if not is_within_root(target_abs, root_abs):
        return PostWriteVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            content_hash_match=False,
            size_bytes=None,
            destination_version=None,
            warnings=("Destination failed containment verification.",),
            message="Post-write root containment check failed.",
        )

    rep = inspect_path_reparse_state(target_abs)
    if not rep.exists or rep.is_reparse_or_symlink:
        return PostWriteVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            content_hash_match=False,
            size_bytes=None,
            destination_version=None,
            warnings=("Destination missing or became a reparse point.",),
            message="Written destination could not be verified.",
        )

    try:
        st = os.lstat(target_abs)
        par_st = os.lstat(parent_abs)
        if not stat.S_ISREG(st.st_mode):
            return PostWriteVerificationReport(
                verified=False,
                verification_status="PARTIAL",
                content_hash_match=False,
                size_bytes=None,
                destination_version=None,
                warnings=("Written path is not an ordinary file.",),
                message="Destination type verification failed.",
            )
        with open(target_abs, "rb") as fh:
            actual_bytes = fh.read(max_result_bytes + 1)
    except OSError as exc:
        return PostWriteVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            content_hash_match=False,
            size_bytes=None,
            destination_version=None,
            warnings=(f"Read-back failed: {type(exc).__name__}",),
            message="Write committed, but post-write read-back verification failed.",
        )

    actual_sha = compute_sha256(actual_bytes)
    hash_ok = actual_sha == expected_sha256 and len(actual_bytes) == len(expected_bytes)

    try:
        decoded = detect_and_decode_bytes(actual_bytes)
        enc = decoded.encoding
        bom = decoded.bom_present
        nl = detect_newline_style(decoded.text)
        ends_nl = decoded.text.endswith(("\n", "\r"))
    except TextControlError:
        enc = "utf-8"
        bom = False
        nl = NewlineStyle.NONE
        ends_nl = False

    f_ident = FileObjectIdentity.from_stat(st, entry_type="file", is_reparse_or_symlink=False)
    p_ident = FileObjectIdentity.from_stat(par_st, entry_type="directory", is_reparse_or_symlink=False)
    dest_ver = build_content_version(
        root_id=root_id,
        relative_path=relative_path,
        file_identity=f_ident,
        parent_identity=p_ident,
        raw_bytes=actual_bytes,
        modified_at_ns=getattr(st, "st_mtime_ns", None),
        encoding=enc,
        bom_present=bom,
        newline_style=nl,
        ends_with_newline=ends_nl,
    )

    if not hash_ok:
        return PostWriteVerificationReport(
            verified=False,
            verification_status="PARTIAL",
            content_hash_match=False,
            size_bytes=len(actual_bytes),
            destination_version=dest_ver,
            warnings=("Observed SHA-256 differs from committed payload (concurrent external write?).",),
            message="File write committed, but post-write content hash differed on read-back.",
        )

    return PostWriteVerificationReport(
        verified=True,
        verification_status="VERIFIED",
        content_hash_match=True,
        size_bytes=len(actual_bytes),
        destination_version=dest_ver,
        warnings=(),
        message=f"Verified written text content for '{relative_path}' ({len(actual_bytes)} bytes, sha256={actual_sha[:12]}).",
    )
