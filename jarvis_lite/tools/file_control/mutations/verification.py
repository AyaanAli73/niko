"""Post-operation readback verification for folder creation, exclusive file creation, and renaming."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.tools.file_control.mutations.models import FileObjectIdentity
from jarvis_lite.tools.file_control.path_validator import is_within_root
from jarvis_lite.tools.file_control.reparse_guard import inspect_path_reparse_state


@dataclass(frozen=True)
class MutationVerificationReport:
    verified: bool
    verification_status: str  # VERIFIED, UNVERIFIED, PARTIAL
    destination_exists: bool
    source_removed: bool | None
    identity_matched: bool | None
    observed_entry_type: str | None
    observed_size_bytes: int | None
    destination_identity: FileObjectIdentity | None
    warnings: tuple[str, ...]
    message: str


def verify_created_directory(
    *,
    root_abs: Path,
    destination: Path,
) -> MutationVerificationReport:
    """Inspect created directory via non-following lstat and verify containment."""
    if not is_within_root(destination, root_abs):
        return MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=False,
            source_removed=None,
            identity_matched=None,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=("Created destination escaped containment check.",),
            message="Folder creation containment verification failed.",
        )

    rep = inspect_path_reparse_state(destination)
    if not rep.exists:
        return MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=False,
            source_removed=None,
            identity_matched=None,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=(),
            message="Folder creation submitted, but destination was not observed on disk.",
        )

    try:
        st = os.lstat(destination)
    except OSError as exc:
        return MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=True,
            source_removed=None,
            identity_matched=None,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=(f"Metadata readback failed: {type(exc).__name__}",),
            message="Folder creation submitted, but final metadata verification failed.",
        )

    if rep.is_reparse_or_symlink or not stat.S_ISDIR(st.st_mode):
        return MutationVerificationReport(
            verified=False,
            verification_status="PARTIAL",
            destination_exists=True,
            source_removed=None,
            identity_matched=None,
            observed_entry_type="reparse" if rep.is_reparse_or_symlink else "file",
            observed_size_bytes=None,
            destination_identity=None,
            warnings=("Observed entry is not an ordinary directory.",),
            message="Destination exists but failed ordinary-directory verification.",
        )

    ident = FileObjectIdentity.from_stat(st, entry_type="directory", is_reparse_or_symlink=False)
    return MutationVerificationReport(
        verified=True,
        verification_status="VERIFIED",
        destination_exists=True,
        source_removed=None,
        identity_matched=True,
        observed_entry_type="directory",
        observed_size_bytes=None,
        destination_identity=ident,
        warnings=(),
        message=f"Verified directory '{destination.name}' exists inside approved root.",
    )


def verify_created_empty_file(
    *,
    root_abs: Path,
    destination: Path,
) -> MutationVerificationReport:
    """Verify newly created empty file exists, is ordinary file, and report observed byte size."""
    if not is_within_root(destination, root_abs):
        return MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=False,
            source_removed=None,
            identity_matched=None,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=("Destination failed containment verification.",),
            message="File creation containment verification failed.",
        )

    rep = inspect_path_reparse_state(destination)
    if not rep.exists:
        return MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=False,
            source_removed=None,
            identity_matched=None,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=(),
            message="File creation submitted, but destination was not observed on disk.",
        )

    try:
        st = os.lstat(destination)
    except OSError as exc:
        return MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=True,
            source_removed=None,
            identity_matched=None,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=(f"Metadata readback failed: {type(exc).__name__}",),
            message="File creation submitted, but metadata inspection failed.",
        )

    if rep.is_reparse_or_symlink or not stat.S_ISREG(st.st_mode):
        return MutationVerificationReport(
            verified=False,
            verification_status="PARTIAL",
            destination_exists=True,
            source_removed=None,
            identity_matched=None,
            observed_entry_type="reparse" if rep.is_reparse_or_symlink else "directory",
            observed_size_bytes=None,
            destination_identity=None,
            warnings=("Observed entry is not an ordinary file.",),
            message="Destination exists but failed ordinary-file verification.",
        )

    ident = FileObjectIdentity.from_stat(st, entry_type="file", is_reparse_or_symlink=False)
    warns: list[str] = []
    if int(st.st_size) != 0:
        warns.append(f"Expected 0 bytes after exclusive creation, but observed {st.st_size} bytes (concurrent external write?).")
    return MutationVerificationReport(
        verified=True,
        verification_status="VERIFIED",
        destination_exists=True,
        source_removed=None,
        identity_matched=True,
        observed_entry_type="file",
        observed_size_bytes=int(st.st_size),
        destination_identity=ident,
        warnings=tuple(warns),
        message=f"Verified empty file '{destination.name}' ({int(st.st_size)} bytes) inside approved root.",
    )


def verify_renamed_entry(
    *,
    root_abs: Path,
    source_path: Path,
    destination: Path,
    expected_entry_type: str,
    source_identity_before: FileObjectIdentity,
) -> MutationVerificationReport:
    """Verify destination exists, matches pre-rename object identity where supported, and source disappeared."""
    if not is_within_root(destination, root_abs):
        return MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=False,
            source_removed=None,
            identity_matched=None,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=("Renamed destination escaped root containment check.",),
            message="Rename containment verification failed.",
        )

    src_still_exists = os.path.lexists(source_path) and source_path.name != destination.name
    if src_still_exists and source_path.name.casefold() == destination.name.casefold():
        # Case-insensitive filesystem resolves both spellings to same directory entry
        src_still_exists = False

    rep = inspect_path_reparse_state(destination)
    if not rep.exists:
        return MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=False,
            source_removed=not src_still_exists,
            identity_matched=False,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=(),
            message="Rename submitted, but destination could not be observed.",
        )

    try:
        st = os.lstat(destination)
    except OSError as exc:
        return MutationVerificationReport(
            verified=False,
            verification_status="UNVERIFIED",
            destination_exists=True,
            source_removed=not src_still_exists,
            identity_matched=None,
            observed_entry_type=None,
            observed_size_bytes=None,
            destination_identity=None,
            warnings=(f"Destination metadata readback failed: {type(exc).__name__}",),
            message="Rename submitted, but final metadata verification failed.",
        )

    actual_type = "directory" if stat.S_ISDIR(st.st_mode) else ("file" if stat.S_ISREG(st.st_mode) else "unknown")
    if rep.is_reparse_or_symlink or actual_type != expected_entry_type:
        return MutationVerificationReport(
            verified=False,
            verification_status="PARTIAL",
            destination_exists=True,
            source_removed=not src_still_exists,
            identity_matched=False,
            observed_entry_type=actual_type,
            observed_size_bytes=int(st.st_size) if actual_type == "file" else None,
            destination_identity=None,
            warnings=(f"Observed destination type '{actual_type}' did not match expected '{expected_entry_type}'.",),
            message="Rename destination type verification failed.",
        )

    dest_ident = FileObjectIdentity.from_stat(st, entry_type=actual_type, is_reparse_or_symlink=False)
    id_match = source_identity_before.matches_same_object(dest_ident)
    warns: list[str] = []
    if src_still_exists:
        warns.append("Original source name reappeared after rename (concurrent external write?).")
    if not id_match:
        warns.append("Object identity could not be confirmed identical to pre-rename source.")

    fully_verified = id_match and not src_still_exists
    return MutationVerificationReport(
        verified=fully_verified,
        verification_status="VERIFIED" if fully_verified else "PARTIAL",
        destination_exists=True,
        source_removed=not src_still_exists,
        identity_matched=id_match,
        observed_entry_type=actual_type,
        observed_size_bytes=int(st.st_size) if actual_type == "file" else None,
        destination_identity=dest_ident,
        warnings=tuple(warns),
        message=(
            f"Verified rename of '{source_path.name}' -> '{destination.name}'."
            if fully_verified
            else f"Rename submitted for '{destination.name}', with partial verification caveats."
        ),
    )
