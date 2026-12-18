"""Bounded, encoding-aware plain-text file reader."""

from __future__ import annotations

import os
from pathlib import Path

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.file_control.editing.content_version import build_content_version
from jarvis_lite.tools.file_control.editing.eligibility import (
    AuthorizedTextTarget,
    authorize_text_operation,
    validate_existing_text_target,
)
from jarvis_lite.tools.file_control.editing.encoding import detect_and_decode_bytes
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import TextOperation, TextReadResult
from jarvis_lite.tools.file_control.editing.newline_policy import detect_newline_style
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry


def read_bounded_bytes(
    *,
    target_abs: Path,
    max_bytes: int,
) -> tuple[bytes, os.stat_result]:
    """Read at most max_bytes + 1 bytes without loading oversized files into memory."""
    try:
        st = os.lstat(target_abs)
    except OSError as exc:
        raise TextControlError("FILE_SHARING_VIOLATION", f"Cannot stat target file: {type(exc).__name__}") from exc

    if int(st.st_size) > max_bytes:
        raise TextControlError(
            "TEXT_FILE_TOO_LARGE",
            f"File size ({st.st_size} bytes) exceeds configured limit ({max_bytes} bytes).",
        )

    try:
        with open(target_abs, "rb") as fh:
            raw = fh.read(max_bytes + 1)
    except OSError as exc:
        raise TextControlError("FILE_SHARING_VIOLATION", f"Cannot read file: {type(exc).__name__}") from exc

    if len(raw) > max_bytes:
        raise TextControlError(
            "TEXT_FILE_TOO_LARGE",
            f"File byte size exceeds configured limit ({max_bytes} bytes).",
        )
    return raw, st


def read_approved_text_file(
    *,
    root_registry: ApprovedRootRegistry,
    files_config: FilesConfig,
    root_name: str,
    relative_path: str,
    requested_encoding: str | None = None,
    max_characters: int | None = None,
    project_root: Path | None = None,
    operation_for_auth: TextOperation = TextOperation.READ_TEXT,
    skip_auth_if_target: AuthorizedTextTarget | None = None,
) -> tuple[TextReadResult, bytes, AuthorizedTextTarget]:
    """Authorize, validate, read bounded bytes, decode strictly, and build TextContentVersion."""
    if skip_auth_if_target is None:
        root, rcfg = authorize_text_operation(
            root_registry=root_registry,
            files_config=files_config,
            root_name=root_name,
            operation=operation_for_auth,
        )
        target = validate_existing_text_target(
            root=root,
            root_config=rcfg,
            relative_path=relative_path,
            operation=operation_for_auth,
            files_config=files_config,
            project_root=project_root,
        )
    else:
        target = skip_auth_if_target

    limit_bytes = (
        files_config.text.max_read_bytes
        if operation_for_auth == TextOperation.READ_TEXT
        else files_config.text.max_edit_bytes
    )
    raw_bytes, st = read_bounded_bytes(target_abs=target.target_abs, max_bytes=limit_bytes)
    decoded = detect_and_decode_bytes(raw_bytes, requested_encoding=requested_encoding)
    nl_style = detect_newline_style(decoded.text)
    ends_nl = decoded.text.endswith(("\n", "\r"))

    assert target.file_identity is not None
    version = build_content_version(
        root_id=target.root.root_id,
        relative_path=target.relative_path,
        file_identity=target.file_identity,
        parent_identity=target.parent_identity,
        raw_bytes=raw_bytes,
        modified_at_ns=getattr(st, "st_mtime_ns", None),
        encoding=decoded.encoding,
        bom_present=decoded.bom_present,
        newline_style=nl_style,
        ends_with_newline=ends_nl,
    )

    out_text = decoded.text
    truncated = False
    if max_characters is not None and max_characters > 0 and len(out_text) > max_characters:
        out_text = out_text[:max_characters]
        truncated = True

    res = TextReadResult(
        root_id=target.root.root_id,
        relative_path=target.relative_path,
        content=out_text,
        encoding=decoded.encoding,
        bom_present=decoded.bom_present,
        newline_style=nl_style,
        size_bytes=len(raw_bytes),
        character_count=len(decoded.text),
        truncated=truncated,
        version=version,
        warnings=("Preview truncated to requested max_characters.",) if truncated else (),
    )
    return res, raw_bytes, target
