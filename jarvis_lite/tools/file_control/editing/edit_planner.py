"""Read-only edit planning for create_text, initialize_text, append_text, replace_text, and replace_content."""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.file_control.editing.edit_preview import build_edit_preview
from jarvis_lite.tools.file_control.editing.eligibility import (
    authorize_text_operation,
    check_text_extension_eligible,
    validate_existing_text_target,
)
from jarvis_lite.tools.file_control.editing.encoding import (
    encode_text_bytes,
    validate_text_payload_unicode,
)
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import (
    NewlineStyle,
    OccurrencePolicy,
    TextContentVersion,
    TextEditPlan,
    TextOperation,
)
from jarvis_lite.tools.file_control.editing.newline_policy import (
    detect_newline_style,
    newline_sequence_for_style,
    normalize_inserted_fragment,
)
from jarvis_lite.tools.file_control.editing.text_reader import read_approved_text_file
from jarvis_lite.tools.file_control.mutations.collision_detector import CollisionDetector
from jarvis_lite.tools.file_control.mutations.destination_resolver import (
    build_destination_path,
    resolve_approved_parent,
)
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.filename_validator import (
    validate_single_component_name,
)
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry


def _validate_payload_size(text: str, *, max_payload_bytes: int, encoding: str) -> None:
    validate_text_payload_unicode(text)
    raw = text.encode("utf-8", errors="strict")
    if len(raw) > max_payload_bytes:
        raise TextControlError(
            "TEXT_PAYLOAD_TOO_LARGE",
            f"Text payload ({len(raw)} UTF-8 bytes) exceeds limit ({max_payload_bytes} bytes).",
        )


def _replace_specific_occurrence(text: str, old: str, new: str, idx_1_based: int) -> str:
    start = 0
    for cur in range(1, idx_1_based + 1):
        pos = text.find(old, start)
        if pos < 0:
            raise TextControlError(
                "TEXT_MATCH_NOT_FOUND",
                f"Requested occurrence #{idx_1_based} was not found.",
            )
        if cur == idx_1_based:
            return text[:pos] + new + text[pos + len(old) :]
        start = pos + len(old)
    raise TextControlError("TEXT_MATCH_NOT_FOUND", "Target occurrence was not found.")


def plan_create_text_file(
    *,
    request_id: str,
    root_name: str,
    relative_parent: str,
    name: str,
    text: str,
    files_config: FilesConfig,
    root_registry: ApprovedRootRegistry,
    project_root: Path | None = None,
    encoding: str | None = None,
) -> TextEditPlan:
    """Plan exclusive creation of a brand-new text file containing literal content."""
    tcfg = files_config.text
    _validate_payload_size(text, max_payload_bytes=tcfg.max_payload_bytes, encoding=encoding or tcfg.default_encoding)
    root, _ = authorize_text_operation(
        root_registry=root_registry,
        files_config=files_config,
        root_name=root_name,
        operation=TextOperation.CREATE_TEXT,
    )
    try:
        clean_name = validate_single_component_name(name, item_label="filename")
        check_text_extension_eligible(clean_name, files_config)
        parent = resolve_approved_parent(
            approved_root=root,
            relative_parent=relative_parent,
            files_config=files_config,
            project_root=project_root,
        )
        dest_abs, dest_rel = build_destination_path(
            parent=parent,
            validated_name=clean_name,
            project_root=project_root,
        )
    except FileMutationError as exc:
        code_map = {
            "PARENT_DIRECTORY_NOT_FOUND": "SOURCE_NOT_FOUND",
            "REPARSE_POINT_REJECTED": "REPARSE_POINT_REJECTED",
            "PROTECTED_PATH": "PROTECTED_PATH",
        }
        raise TextControlError(code_map.get(exc.error_code, "PATH_OUTSIDE_APPROVED_ROOT"), exc.message) from exc

    col = CollisionDetector.check_destination(
        parent_dir=parent.parent_abs,
        destination_path=dest_abs,
        requested_name=clean_name,
    )
    if col.collision_detected:
        raise TextControlError(
            "DESTINATION_ALREADY_EXISTS",
            col.reason or f"Destination '{clean_name}' already exists; existing file preserved.",
        )

    enc = (encoding or tcfg.default_encoding).lower()
    norm_text = normalize_inserted_fragment(
        text,
        target_style=NewlineStyle.NONE,
        default_newline=tcfg.default_newline,
    )
    resulting_bytes = encode_text_bytes(norm_text, encoding=enc, bom_present=(enc == "utf-8-sig"))
    if len(resulting_bytes) > tcfg.max_result_bytes:
        raise TextControlError("TEXT_PAYLOAD_TOO_LARGE", "Resulting byte length exceeds configured maximum.")

    nl_style = detect_newline_style(norm_text)
    preview = build_edit_preview(
        original_text="",
        proposed_text=norm_text,
        original_bytes_len=0,
        resulting_bytes_len=len(resulting_bytes),
        matched_count=0,
        encoding=enc,
        newline_style=nl_style,
        backup_required=False,
        confirmation_required=False,
        max_diff_lines=tcfg.max_diff_lines,
        max_preview_characters=tcfg.max_preview_characters,
    )
    return TextEditPlan(
        plan_id=uuid.uuid4().hex[:12],
        request_id=request_id,
        operation=TextOperation.CREATE_TEXT,
        root_id=root.root_id,
        relative_path=dest_rel,
        source_version=None,
        original_bytes=None,
        resulting_bytes=resulting_bytes,
        resulting_text=norm_text,
        encoding=enc,
        bom_present=(enc in {"utf-8-sig", "utf-16-le", "utf-16-be"}),
        newline_style=nl_style,
        no_change=False,
        backup_required=False,
        confirmation_required=False,
        preview=preview,
        expires_at=time.monotonic() + 300.0,
        resolved_root_path=parent.root_abs,
        resolved_parent_path=parent.parent_abs,
        resolved_target_path=dest_abs,
    )


def plan_text_edit(
    *,
    request_id: str,
    operation: TextOperation,
    root_name: str,
    relative_path: str,
    files_config: FilesConfig,
    root_registry: ApprovedRootRegistry,
    project_root: Path | None = None,
    text: str = "",
    append_newline: bool = False,
    old_text: str | None = None,
    new_text: str | None = None,
    occurrence: OccurrencePolicy = OccurrencePolicy.UNSPECIFIED,
    occurrence_index: int | None = None,
    expected_version_id: str | None = None,
) -> TextEditPlan:
    """Plan initialize, append, targeted replace, or full replacement without writing to disk."""
    assert operation in {
        TextOperation.INITIALIZE_TEXT,
        TextOperation.APPEND_TEXT,
        TextOperation.REPLACE_TEXT,
        TextOperation.REPLACE_CONTENT,
    }
    tcfg = files_config.text
    root, rcfg = authorize_text_operation(
        root_registry=root_registry,
        files_config=files_config,
        root_name=root_name,
        operation=operation,
    )
    target = validate_existing_text_target(
        root=root,
        root_config=rcfg,
        relative_path=relative_path,
        operation=operation,
        files_config=files_config,
        project_root=project_root,
    )
    read_res, orig_bytes, _ = read_approved_text_file(
        root_registry=root_registry,
        files_config=files_config,
        root_name=root.root_id,
        relative_path=target.relative_path,
        project_root=project_root,
        operation_for_auth=operation,
        skip_auth_if_target=target,
    )
    ver: TextContentVersion = read_res.version

    if expected_version_id and expected_version_id != ver.version_id:
        raise TextControlError(
            "TEXT_CONTENT_VERSION_STALE",
            "Observed content version ID no longer matches file on disk.",
        )

    orig_text = read_res.content
    enc = ver.encoding if tcfg.preserve_existing_encoding else tcfg.default_encoding
    bom = ver.bom_present if tcfg.preserve_existing_encoding else False
    orig_nl = ver.newline_style
    matched_count = 0
    backup_req = False
    conf_req = False

    if operation == TextOperation.INITIALIZE_TEXT:
        if len(orig_bytes) != 0:
            raise TextControlError(
                "FILE_NOT_EMPTY",
                f"File '{target.relative_path}' already contains {len(orig_bytes)} bytes; use append or replace explicitly.",
            )
        _validate_payload_size(text, max_payload_bytes=tcfg.max_payload_bytes, encoding=enc)
        proposed_text = normalize_inserted_fragment(
            text,
            target_style=NewlineStyle.NONE,
            default_newline=tcfg.default_newline,
        )
        backup_req = False
        conf_req = False

    elif operation == TextOperation.APPEND_TEXT:
        _validate_payload_size(text, max_payload_bytes=tcfg.max_payload_bytes, encoding=enc)
        fragment = normalize_inserted_fragment(
            text,
            target_style=orig_nl,
            default_newline=tcfg.default_newline,
        )
        if append_newline and orig_text and not orig_text.endswith(("\n", "\r")):
            sep = newline_sequence_for_style(orig_nl, default_newline=tcfg.default_newline)
            proposed_text = orig_text + sep + fragment
        else:
            proposed_text = orig_text + fragment
        backup_req = bool(tcfg.require_verified_backup and len(orig_bytes) > 0)
        conf_req = False

    elif operation == TextOperation.REPLACE_TEXT:
        if not old_text:
            raise TextControlError("TEXT_MATCH_NOT_FOUND", "Search text ('old_text') to replace cannot be empty.")
        if new_text is None:
            raise TextControlError("TEXT_ENCODING_UNSUPPORTED", "Replacement text ('new_text') is required.")
        _validate_payload_size(new_text, max_payload_bytes=tcfg.max_payload_bytes, encoding=enc)

        # Adapt newline sequence inside literal old/new only if target uses CRLF/LF cleanly
        search_pat = old_text
        if search_pat not in orig_text and orig_nl == NewlineStyle.CRLF and "\n" in search_pat and "\r\n" not in search_pat:
            search_pat = search_pat.replace("\n", "\r\n")

        matched_count = orig_text.count(search_pat)
        if matched_count == 0:
            raise TextControlError(
                "TEXT_MATCH_NOT_FOUND",
                f"Target text snippet was not found inside '{target.relative_path}'.",
            )
        if matched_count > tcfg.max_replacement_matches:
            raise TextControlError(
                "TEXT_PAYLOAD_TOO_LARGE",
                f"Found {matched_count} matches exceeding configured limit ({tcfg.max_replacement_matches}).",
            )

        rep_frag = normalize_inserted_fragment(
            new_text,
            target_style=orig_nl,
            default_newline=tcfg.default_newline,
        )
        if occurrence == OccurrencePolicy.UNSPECIFIED and matched_count > 1:
            raise TextControlError(
                "TEXT_MATCH_AMBIGUOUS",
                f"Found {matched_count} matches for target text in '{target.relative_path}'. Specify 'first', an index, or 'all'.",
                details={"matched_count": matched_count},
            )
        if occurrence == OccurrencePolicy.SPECIFIC_INDEX:
            if occurrence_index is None or occurrence_index < 1 or occurrence_index > matched_count:
                raise TextControlError(
                    "TEXT_MATCH_NOT_FOUND",
                    f"Occurrence index {occurrence_index} out of range (1..{matched_count}).",
                )
            proposed_text = _replace_specific_occurrence(orig_text, search_pat, rep_frag, occurrence_index)
        elif occurrence == OccurrencePolicy.ALL_EXPLICITLY_REQUESTED:
            proposed_text = orig_text.replace(search_pat, rep_frag)
        else:
            proposed_text = orig_text.replace(search_pat, rep_frag, 1)

        backup_req = bool(tcfg.require_verified_backup and len(orig_bytes) > 0)
        conf_req = bool(
            tcfg.require_replacement_confirmation
            and occurrence == OccurrencePolicy.ALL_EXPLICITLY_REQUESTED
            and matched_count > 1
        )

    else:  # REPLACE_CONTENT
        _validate_payload_size(text, max_payload_bytes=tcfg.max_payload_bytes, encoding=enc)
        proposed_text = normalize_inserted_fragment(
            text,
            target_style=orig_nl,
            default_newline=tcfg.default_newline,
        )
        backup_req = bool(tcfg.require_verified_backup and len(orig_bytes) > 0)
        conf_req = bool(tcfg.require_replacement_confirmation)

    resulting_bytes = encode_text_bytes(proposed_text, encoding=enc, bom_present=bom)
    if len(resulting_bytes) > tcfg.max_result_bytes:
        raise TextControlError(
            "TEXT_PAYLOAD_TOO_LARGE",
            f"Resulting size ({len(resulting_bytes)} bytes) exceeds max_result_bytes ({tcfg.max_result_bytes}).",
        )

    no_change = resulting_bytes == orig_bytes
    if no_change:
        backup_req = False
        conf_req = False

    preview = build_edit_preview(
        original_text=orig_text,
        proposed_text=proposed_text,
        original_bytes_len=len(orig_bytes),
        resulting_bytes_len=len(resulting_bytes),
        matched_count=matched_count,
        encoding=enc,
        newline_style=orig_nl,
        backup_required=backup_req,
        confirmation_required=conf_req,
        max_diff_lines=tcfg.max_diff_lines,
        max_preview_characters=tcfg.max_preview_characters,
    )

    return TextEditPlan(
        plan_id=uuid.uuid4().hex[:12],
        request_id=request_id,
        operation=operation,
        root_id=target.root.root_id,
        relative_path=target.relative_path,
        source_version=ver,
        original_bytes=orig_bytes,
        resulting_bytes=resulting_bytes,
        resulting_text=proposed_text,
        encoding=enc,
        bom_present=bom,
        newline_style=orig_nl,
        no_change=no_change,
        backup_required=backup_req,
        confirmation_required=conf_req,
        preview=preview,
        expires_at=ver.expires_at,
        resolved_root_path=target.root_abs,
        resolved_parent_path=target.parent_abs,
        resolved_target_path=target.target_abs,
    )
