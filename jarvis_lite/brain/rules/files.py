"""Deterministic multilingual rules for scoped file search, creation, and renaming."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.argument_parser import detect_script_locale, restore_literal_argument
from jarvis_lite.brain.clarification import build_clarification
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry
from jarvis_lite.tools.file_control.file_search_parser import parse_file_search_command
from jarvis_lite.tools.file_control.mutations.file_mutation_parser import (
    parse_file_mutation_command,
)

_FOLDER_EXT_ALIASES = {"folder", "folders", "directory", "directories"}

_UNSCOPED_FIND_RE = re.compile(
    r"^(?:find|search\s+for|locate)\s+([A-Za-z0-9_.\-]+\.[A-Za-z0-9]{1,8}|__BQL_\d+__)$",
    re.IGNORECASE,
)

_DIRECT_RENAME_RE = re.compile(
    r"^rename\s+(?:file\s+|folder\s+)?(__BQL_\d+__|\S+)\s+(?:to|as|into)\s+(__BQL_\d+__|\S+)(?:\s+in\s+(\S+))?$",
    re.IGNORECASE,
)

_SCOPED_HINDI_FIND_RE = re.compile(
    r"^(desktop|desk|documents?|docs|downloads?|projects?|डेस्कटॉप|डॉक्यूमेंट्स|डाउनलोड्स|प्रोजेक्ट्स)\s+(?:mein|par|pe|में|पर)\s+(.+?)\s+(?:dhundo|khojo|dikhao|search\s+karo|खोजो|ढूंढो|दिखाओ)$",
    re.IGNORECASE,
)

_HINDI_EXT_TO_TYPE = {
    "pdf": "pdf",
    "pdfs": "pdf",
    "पीडीएफ": "pdf",
    "image": "images",
    "images": "images",
    "photos": "images",
    "video": "videos",
    "videos": "videos",
    "python": "python",
    "text": "text",
}


def _match_files(cmd: NormalizedCommand, deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    loc = detect_script_locale(text)

    # 1. File mutations first (create_folder, create_file, rename_file, rename_folder)
    m_ren = _DIRECT_RENAME_RE.match(text)
    if m_ren:
        src = restore_literal_argument(m_ren.group(1), cmd)
        dst = restore_literal_argument(m_ren.group(2), cmd)
        root_tok = m_ren.group(3)
        root = deps["aliases"].resolve_root(root_tok) if root_tok else None
        args: dict[str, Any] = {"source_relative_path": src, "new_name": dst}
        if root:
            args["root"] = root
        return RuleMatchOutcome(
            rule_id="files_rename_file",
            intent_id="filesystem.rename",
            locale=loc,
            tool_id="files.rename_file",
            arguments=args,
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("rename_literals_preserved",),
        )

    mut_res = parse_file_mutation_command(cmd.command_representation)
    if mut_res.matched:
        if mut_res.is_stop_request:
            return RuleMatchOutcome(
                rule_id="files_stop",
                intent_id="assistant.stop",
                locale=loc,
                tool_id="automation.stop",
                confidence_class=MatchConfidenceClass.EXACT,
            )
        if mut_res.is_compound:
            return RuleMatchOutcome(
                rule_id="files_compound",
                intent_id="filesystem.create_file",
                locale=loc,
                confidence_class=MatchConfidenceClass.NO_MATCH,
                error_code="COMPOUND_COMMAND_UNSUPPORTED",
                unsupported_reason=mut_res.reason or "Compound file mutation request is not supported.",
            )
        if mut_res.missing_info_message:
            return RuleMatchOutcome(
                rule_id="files_mutation_clarify",
                intent_id=mut_res.command_id.replace("files.", "filesystem.", 1)
                if mut_res.command_id.startswith("files.")
                else "filesystem.create_folder",
                locale=loc,
                clarification=build_clarification(
                    originating_request_id="",
                    missing_slots=("root", "name"),
                    question=mut_res.missing_info_message,
                    permitted_candidates=("desktop", "documents", "downloads", "projects"),
                ),
                error_code="CLARIFICATION_REQUIRED",
            )
        intent_map = {
            "files.create_folder": "filesystem.create_folder",
            "files.create_file": "filesystem.create_file",
            "files.rename_file": "filesystem.rename",
            "files.rename_folder": "filesystem.rename_folder",
        }
        iid = intent_map.get(mut_res.command_id)
        if iid:
            payload = dict(mut_res.payload)
            for path_field in ("name", "new_name", "source_relative_path"):
                val = str(payload.get(path_field, "")).strip()
                if val and (".." in val or "/" in val or "\\" in val):
                    return RuleMatchOutcome(
                        rule_id="files_mutation_invalid",
                        intent_id=iid,
                        locale=loc,
                        confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
                        invalid_argument=True,
                        error_code="INVALID_ARGUMENT",
                        error_message="Path traversal or path separators are not allowed in file or folder names.",
                    )
            src_rel = str(payload.get("source_relative_path", "")).strip().lower()
            if mut_res.command_id in {"files.rename_file", "files.rename_folder"} and src_rel in {
                "it", "that", "this", "file", "folder", "woh", "usko", "isko"
            }:
                return RuleMatchOutcome(
                    rule_id="files_rename_clarify",
                    intent_id=iid,
                    locale=loc,
                    confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
                    clarification=build_clarification(
                        originating_request_id="",
                        missing_slots=("source_relative_path",),
                        question="Sir, kis exact file ya folder ka naam badalna hai?",
                    ),
                    error_code="CLARIFICATION_REQUIRED",
                )
            return RuleMatchOutcome(
                rule_id=mut_res.command_id.replace(".", "_"),
                intent_id=iid,
                locale=loc,
                tool_id=mut_res.command_id,
                arguments=payload,
                confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                evidence_reasons=("file_mutation_parsed",),
            )

    # 2. Unscoped file find without approved root -> ask clarification rather than guessing
    m_unscoped = _UNSCOPED_FIND_RE.match(text)
    if m_unscoped:
        return RuleMatchOutcome(
            rule_id="files_search_missing_root",
            intent_id="filesystem.search",
            locale=loc,
            confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
            clarification=build_clarification(
                originating_request_id="",
                missing_slots=("root",),
                question="Sir, kis approved folder (Desktop, Documents, Downloads, ya Projects) mein search karna hai?",
                permitted_candidates=("desktop", "documents", "downloads", "projects"),
            ),
            error_code="CLARIFICATION_REQUIRED",
        )

    # 3. Simple EN/HI/Hinglish scoped find phrases e.g. 'Downloads mein PDF dhundo', 'डाउनलोड्स में पीडीएफ खोजो'
    m_shf = _SCOPED_HINDI_FIND_RE.match(text)
    if m_shf:
        root_tok = deps["aliases"].resolve_root(m_shf.group(1))
        item = restore_literal_argument(m_shf.group(2), cmd)
        low_item = item.lower().replace("files", "").strip()
        if root_tok and low_item in _HINDI_EXT_TO_TYPE:
            return RuleMatchOutcome(
                rule_id="files_find",
                intent_id="filesystem.search",
                locale=loc,
                tool_id="files.find",
                arguments={"root": root_tok, "file_type": _HINDI_EXT_TO_TYPE[low_item]},
                confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                evidence_reasons=("scoped_root_file_type_matched",),
            )
        if root_tok and item:
            return RuleMatchOutcome(
                rule_id="files_find",
                intent_id="filesystem.search",
                locale=loc,
                tool_id="files.find",
                arguments={"root": root_tok, "query": item},
                confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                evidence_reasons=("scoped_root_query_matched",),
            )

    # 4. Scoped file search (require explicit file-search/list/metadata verb or noun, never steal read/write/edit/type)
    if (
        not re.match(r"^(?:read|write|append|replace|edit|type)\b", text, re.IGNORECASE)
        and re.search(
            r"\b(?:find|search|list|show|locate|metadata|details|info|latest|recent|files?|pdfs?|folders?|dhundo|khojo|dikhao|batao)\b|खोजो|ढूंढो|दिखाओ|बताओ|पीडीएफ",
            text,
            re.IGNORECASE,
        )
    ):
        fs_res = parse_file_search_command(cmd.command_representation)
    else:
        fs_res = None
    if fs_res and fs_res.matched:
        if fs_res.is_blocked_path:
            return RuleMatchOutcome(
                rule_id="files_blocked_path",
                intent_id="filesystem.search",
                locale=loc,
                tool_id="files.find",
                confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
                invalid_argument=True,
                error_code=fs_res.error_code or "PROTECTED_PATH_FORBIDDEN",
                error_message=fs_res.reason or "Access outside explicitly approved roots is not permitted.",
            )
        if fs_res.is_compound:
            return RuleMatchOutcome(
                rule_id="files_search_compound",
                intent_id="filesystem.search",
                locale=loc,
                confidence_class=MatchConfidenceClass.NO_MATCH,
                error_code="COMPOUND_COMMAND_UNSUPPORTED",
                unsupported_reason=fs_res.reason or "Compound file command is not supported.",
            )
        intent_map = {
            "files.find": "filesystem.search",
            "files.find_latest": "filesystem.find_latest",
            "files.list_roots": "filesystem.list_roots",
            "files.list_directory": "filesystem.list_directory",
            "files.get_metadata": "filesystem.metadata",
        }
        iid = intent_map.get(fs_res.command_id)
        if iid:
            return RuleMatchOutcome(
                rule_id=fs_res.command_id.replace(".", "_"),
                intent_id=iid,
                locale=loc,
                tool_id=fs_res.command_id,
                arguments=dict(fs_res.payload),
                confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                evidence_reasons=("scoped_file_search_matched",),
            )

    return None


def register_file_rules(registry: RuleRegistry) -> None:
    for rid, iid, tid in (
        ("files_find", "filesystem.search", "files.find"),
        ("files_find_latest", "filesystem.find_latest", "files.find_latest"),
        ("files_list_roots", "filesystem.list_roots", "files.list_roots"),
        ("files_list_directory", "filesystem.list_directory", "files.list_directory"),
        ("files_get_metadata", "filesystem.metadata", "files.get_metadata"),
        ("files_create_folder", "filesystem.create_folder", "files.create_folder"),
        ("files_create_file", "filesystem.create_file", "files.create_file"),
        ("files_rename_file", "filesystem.rename", "files.rename_file"),
        ("files_rename_folder", "filesystem.rename_folder", "files.rename_folder"),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"Filesystem operation ({tid})",
                supported_aliases=(),
                target_tool_id=tid,
                required_slots=(),
                priority=862,
                specificity=86,
                matcher=_match_files,
            )
        )
