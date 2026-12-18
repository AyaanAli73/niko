"""Deterministic multilingual (English, Hindi, Hinglish) parser for scoped file search commands."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from jarvis_lite.tools.file_control.metadata import extract_entry_metadata  # noqa: F401

_QUOTE_RE = re.compile(r'"[^"]*"|\'[^\']*\'')
_MASK_PREFIX = "__JQ_"

_WEB_PROVIDER_RE = re.compile(r"\b(?:google|youtube|yt|web|internet)\b|गूगल|यूट्यूब", re.IGNORECASE)

_ROOT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:desktop|desk)\b|डेस्कटॉप", re.IGNORECASE), "desktop"),
    (re.compile(r"\b(?:documents|document|docs)\b|डॉक्यूमेंट्स", re.IGNORECASE), "documents"),
    (re.compile(r"\b(?:downloads|download)\b|डाउनलोड्स", re.IGNORECASE), "downloads"),
)

_ROOT_TOKEN_GROUP = (
    r"(?:desktop|desk|documents?|docs|downloads?|डेस्कटॉप|डॉक्यूमेंट्स|डाउनलोड्स|approved\s+folders?)"
)

_FILE_TYPE_KEYWORDS: dict[str, str] = {
    "pdfs": "pdf",
    "pdf": "pdf",
    "images": "images",
    "image": "images",
    "photos": "images",
    "photo": "images",
    "pictures": "images",
    "picture": "images",
    "videos": "videos",
    "video": "videos",
    "audio": "audio",
    "music": "audio",
    "songs": "audio",
    "python": "python",
    "code": "code",
    "text": "text",
    "spreadsheets": "spreadsheets",
    "spreadsheet": "spreadsheets",
    "excel": "spreadsheets",
    "presentations": "presentations",
    "presentation": "presentations",
    "ppt": "presentations",
    "archives": "archives",
    "archive": "archives",
    "blender": "blender",
}

_BLOCKED_DIRECT_TARGET_RE = re.compile(
    r"(?:\.\.[/\\]|(?<![A-Za-z0-9_])[a-zA-Z]:[/\\]|\\\\|\b(?:c\s+drive|entire\s+computer|full\s+disk|all\s+drives|system32|program\s+files|appdata|\.ssh)\b|\bwindows\s+folder\b)",
    re.IGNORECASE,
)

_COMPOUND_FILE_ACTION_RE = re.compile(
    r"(?:\s+(?:and\s+then|then)\s+|&&|\|\||;|\s+and\s+(?:delete|remove|erase|rename|move|copy|open|launch|edit|write|upload|send|email)\b)",
    re.IGNORECASE,
)

_LIST_ROOTS_RE = re.compile(
    r"^(?:(?:list|show|check|inspect)\s+(?:approved\s+)?(?:search\s+)?(?:roots|folders)|which\s+folders\s+can\s+you\s+search|kaunse\s+folders\s+approved\s+hain|approved\s+folders\s+dikhao)$",
    re.IGNORECASE,
)

_STATUS_RE = re.compile(
    r"^(?:file\s+search\s+status|last\s+file\s+search|scoped\s+search\s+status)$",
    re.IGNORECASE,
)

_CLEAR_RE = re.compile(
    r"^(?:clear\s+file\s+search(?:\s+context)?|reset\s+file\s+search(?:\s+context)?)$",
    re.IGNORECASE,
)

_METADATA_INDEX_RE = re.compile(
    r"^(?:(?:file|item|result)\s+(\d+)\s+(?:details|info|metadata)|(?:details|info|metadata)\s+(?:of|for)\s+(?:file|item|result)\s+(\d+)|file\s+(\d+)\s+ki\s+(?:details|info|jaankari))$",
    re.IGNORECASE,
)

_METADATA_NAME_RE = re.compile(
    r"^(?:(?:metadata|details|info)\s+(?:of|for)\s+(?:file\s+)?(.+?)(?:\s+in\s+(desktop|documents?|downloads?))?|(.+?)\s+ki\s+(?:metadata|details|size|jaankari)\s+batao(?:\s+in\s+(desktop|documents?|downloads?))?)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FileSearchParseResult:
    """Structured outcome from deterministic file-search command parsing."""

    matched: bool
    command_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False
    is_compound: bool = False
    is_blocked_path: bool = False
    error_code: str | None = None
    reason: str | None = None

    def to_json(self) -> str:
        return json.dumps({"command_id": self.command_id, "payload": self.payload}, ensure_ascii=False)


def _mask_quotes(text: str) -> tuple[str, list[str]]:
    captured: list[str] = []

    def _repl(m: re.Match[str]) -> str:
        idx = len(captured)
        captured.append(m.group(0))
        return f"{_MASK_PREFIX}{idx}_"

    return _QUOTE_RE.sub(_repl, text), captured


def _unmask(text: str, captured: list[str]) -> str:
    out = text
    for idx, val in enumerate(captured):
        out = out.replace(f"{_MASK_PREFIX}{idx}_", val)
    return out


def _unwrap_quotes(text: str) -> str:
    s = text.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in {'"', "'"} and s[0] not in s[1:-1]:
        return s[1:-1].strip()
    return s


def _extract_root(unquoted: str) -> tuple[str | None, str]:
    """Return (root_id, text_with_root_preposition_stripped)."""
    root_id: str | None = None
    for pat, rid in _ROOT_PATTERNS:
        if pat.search(unquoted):
            root_id = rid
            break
    if root_id is None:
        return None, unquoted

    cleaned = unquoted
    cleaned = re.sub(
        rf"\s+(?:in|on|from|inside|under)\s+(?:the\s+|my\s+)?{_ROOT_TOKEN_GROUP}\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        rf"^(?:in|inside|on)\s+(?:the\s+|my\s+)?{_ROOT_TOKEN_GROUP}\b\s*(?:par|pe|mein|पर|में)?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        rf"\b(?:the\s+|my\s+)?{_ROOT_TOKEN_GROUP}\s+(?:par|pe|mein|ki|ke|ka|पर|में|की|के)\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        rf"\b{_ROOT_TOKEN_GROUP}\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    return root_id, " ".join(cleaned.split())


def _extract_filters(cleaned_masked: str, captured: list[str], root_id: str | None) -> dict[str, Any]:
    work = cleaned_masked
    payload: dict[str, Any] = {}
    if root_id:
        payload["root"] = root_id

    # Size filter: "larger/bigger/greater than 10 MB" or "smaller/under/less than 500 KB"
    m_min = re.search(
        r"\b(?:larger|bigger|greater|more)\s+than\s+(\d+(?:\.\d+)?)\s*(b|bytes?|kb|mb|gb|kib|mib|gib)\b|\b(?:over|above)\s+(\d+(?:\.\d+)?)\s*(b|bytes?|kb|mb|gb|kib|mib|gib)\b",
        work,
        re.IGNORECASE,
    )
    if m_min:
        num = m_min.group(1) or m_min.group(3)
        unit = m_min.group(2) or m_min.group(4)
        payload["min_size_bytes"] = f"{num} {unit}"
        work = (work[: m_min.start()] + " " + work[m_min.end() :]).strip()

    m_max = re.search(
        r"\b(?:smaller|less|under|below)\s+(?:than\s+)?(\d+(?:\.\d+)?)\s*(b|bytes?|kb|mb|gb|kib|mib|gib)\b",
        work,
        re.IGNORECASE,
    )
    if m_max:
        payload["max_size_bytes"] = f"{m_max.group(1)} {m_max.group(2)}"
        work = (work[: m_max.start()] + " " + work[m_max.end() :]).strip()

    # Date window filter
    m_days = re.search(r"\b(?:in\s+(?:the\s+)?)?(?:last|past)\s+(\d+)\s+days?\b|\bpichle\s+(\d+)\s+din(?:o|on)?\b", work, re.IGNORECASE)
    if m_days:
        days = m_days.group(1) or m_days.group(2)
        payload["modified_window"] = f"last {days} days"
        work = (work[: m_days.start()] + " " + work[m_days.end() :]).strip()
    elif re.search(r"\b(?:modified\s+|created\s+)?today\b|\baaj\b|आज", work, re.IGNORECASE):
        payload["modified_window"] = "today"
        work = re.sub(r"\b(?:modified\s+|created\s+)?today\b|\baaj\s*(?:ki|ke|ka)?\b|आज\s*(?:की|के)?", "", work, flags=re.IGNORECASE).strip()
    elif re.search(r"\b(?:modified\s+|created\s+)?yesterday\b|\bkal\b", work, re.IGNORECASE):
        payload["modified_window"] = "yesterday"
        work = re.sub(r"\b(?:modified\s+|created\s+)?yesterday\b|\bkal\s*(?:ki|ke|ka)?\b", "", work, flags=re.IGNORECASE).strip()

    # Latest flag
    if re.search(r"\b(?:latest|newest|most\s+recent)\b|\bsabse\s+nayi\b|\bsabse\s+naya\b", work, re.IGNORECASE):
        payload["latest"] = True
        work = re.sub(r"\b(?:the\s+)?(?:latest|newest|most\s+recent)\b|\bsabse\s+nayi\b|\bsabse\s+naya\b", "", work, flags=re.IGNORECASE).strip()

    # Entry type ("folders" / "directories" vs "files")
    if re.search(r"\b(?:folders|folder|directories|directory)\b|फोल्डर", work, re.IGNORECASE):
        payload["entry_type"] = "directory"
    elif re.search(r"\b(?:files|file)\b|फाइल(?:ें)?", work, re.IGNORECASE):
        payload["entry_type"] = "file"

    # Explicit extension like *.pdf or .pdf or "pdf files"
    m_ext = re.search(r"(?:^|\s)\*?(\.[a-z0-9]{1,12})\b", work, re.IGNORECASE)
    if m_ext and not work.startswith(_MASK_PREFIX):
        # Avoid stripping literal filename extension if query itself is "report.pdf"
        tok_before = work[: m_ext.start()].strip()
        if not tok_before or tok_before.lower() in {"extension", "ext"}:
            payload["extension"] = m_ext.group(1).lower()
            work = (work[: m_ext.start()] + " " + work[m_ext.end() :]).strip()

    if "extension" not in payload:
        # Semantic file type keyword
        for kw, ftype in sorted(_FILE_TYPE_KEYWORDS.items(), key=lambda kv: len(kv[0]), reverse=True):
            m_ft = re.search(rf"\b{re.escape(kw)}\b(?:\s+(?:files?|documents?))?", work, re.IGNORECASE)
            if m_ft:
                # Only treat as file_type filter if followed by files or standalone type request (not part of quoted string)
                if ftype == "pdf" or re.search(r"\b(?:files?|dikhao|find|search|latest|show|list)\b|फाइल|ढूंढो", work, re.IGNORECASE):
                    payload["file_type"] = ftype
                    work = (work[: m_ft.start()] + " " + work[m_ft.end() :]).strip()
                    break
        if "file_type" not in payload and re.search(r"पीडीएफ", work):
            payload["file_type"] = "pdf"
            work = work.replace("पीडीएफ", " ").strip()

    # Strip boilerplate command verbs/filler words to isolate optional literal query
    stripped = re.sub(
        r"\b(?:find|search|show|list|get|locate|check|modified|created|files?|folders?|directories|directory|named|called|inside|within|in|on|from|all|the|my|what|is|are|for|me|approved|ki|ke|ka|dikhao|batao|dhundo|khojo|search\s+karo)\b|फाइलें|फाइल|फोल्डर|ढूंढो|खोजो|दिखाओ|बताओ|की|के|में|पर",
        " ",
        work,
        flags=re.IGNORECASE,
    )
    stripped = " ".join(stripped.split())
    restored = _unwrap_quotes(_unmask(stripped, captured)).strip()
    if restored:
        if any(ch in restored for ch in ("*", "?")) and "/" not in restored and "\\" not in restored:
            payload["match_mode"] = "glob"
        payload["query"] = restored

    return payload


def parse_file_search_command(raw_or_normalized: str) -> FileSearchParseResult:
    """Deterministically parse scoped local file discovery, listing, and metadata commands."""
    text = raw_or_normalized.strip()
    if not text:
        return FileSearchParseResult(matched=False)

    masked, captured = _mask_quotes(text)

    dry_run = False
    m_dry = re.search(r"(?:^|\s)--dry-run(?=\s|$)", masked, re.IGNORECASE)
    if m_dry:
        dry_run = True
        masked = (masked[: m_dry.start()] + " " + masked[m_dry.end() :]).strip()

    cleaned_masked = " ".join(masked.split())

    # 1. Explicit root/status/clear commands
    if _LIST_ROOTS_RE.match(cleaned_masked):
        return FileSearchParseResult(matched=True, command_id="files.list_roots", dry_run=dry_run)
    if _STATUS_RE.match(cleaned_masked):
        return FileSearchParseResult(matched=True, command_id="files.search_status", dry_run=dry_run)
    if _CLEAR_RE.match(cleaned_masked):
        return FileSearchParseResult(matched=True, command_id="files.clear_search_context", dry_run=dry_run)

    # 2. Snapshot 1-based metadata inspection ("file 2 details", "metadata of result 1")
    m_meta_idx = _METADATA_INDEX_RE.match(cleaned_masked)
    if m_meta_idx:
        idx_str = next((g for g in m_meta_idx.groups() if g), None)
        if idx_str:
            return FileSearchParseResult(
                matched=True,
                command_id="files.get_metadata",
                payload={"index": int(idx_str)},
                dry_run=dry_run,
            )

    m_meta_name = _METADATA_NAME_RE.match(cleaned_masked)
    if m_meta_name:
        target_masked = (m_meta_name.group(1) or m_meta_name.group(3) or "").strip()
        root_hint = (m_meta_name.group(2) or m_meta_name.group(4) or "").strip().lower()
        target = _unwrap_quotes(_unmask(target_masked, captured)).strip()
        payload: dict[str, Any] = {"path": target}
        if root_hint:
            payload["root"] = _extract_root(root_hint)[0] or root_hint
        return FileSearchParseResult(
            matched=True,
            command_id="files.get_metadata",
            payload=payload,
            dry_run=dry_run,
        )

    # 3. Disambiguate away from web search when web provider is named outside quotes without a local root
    has_root_kw = any(p.search(cleaned_masked) for p, _ in _ROOT_PATTERNS) or bool(
        re.search(r"\bapproved\s+folders?\b", cleaned_masked, re.IGNORECASE)
    )
    if _WEB_PROVIDER_RE.search(cleaned_masked) and not has_root_kw:
        return FileSearchParseResult(matched=False)

    has_file_kw = bool(
        re.search(
            r"\b(?:files?|folders?|directories|directory|pdfs?|images|photos|videos|songs|code|python\s+files?|latest\s+files?)\b|फाइल|फोल्डर|पीडीएफ",
            cleaned_masked,
            re.IGNORECASE,
        )
    )
    has_ext_token = bool(re.search(r"\.[a-z0-9]{1,8}\b", cleaned_masked, re.IGNORECASE))
    looks_traversal_or_system = bool(_BLOCKED_DIRECT_TARGET_RE.search(cleaned_masked))

    # Avoid capturing unrelated app opens ("open notepad", "open chrome", "open C:\...\program.exe")
    if re.match(r"^(?:open|launch|start|close|focus|minimize|maximize)\b", cleaned_masked, re.IGNORECASE):
        if re.search(r"\.(?:exe|bat|cmd|ps1|msi|lnk)\b", cleaned_masked, re.IGNORECASE):
            return FileSearchParseResult(matched=False)
        if not (has_root_kw and looks_traversal_or_system) and not looks_traversal_or_system:
            return FileSearchParseResult(matched=False)

    # Check whether this looks like a scoped file query/command at all
    looks_file_cmd = bool(
        has_root_kw
        or looks_traversal_or_system
        or (
            re.match(r"^(?:find|search|list|show|locate|what\s+is\s+(?:in|inside)|what\s+files)\b", cleaned_masked, re.IGNORECASE)
            and (has_file_kw or has_ext_token or bool(captured))
        )
        or (
            re.search(r"(?:dhundo|khojo|dikhao|search\s+karo|ढूंढो|खोजो|दिखाओ)\s*$", cleaned_masked, re.IGNORECASE)
            and (has_root_kw or has_file_kw or has_ext_token)
        )
    )
    if not looks_file_cmd:
        return FileSearchParseResult(matched=False)

    # 4. Reject compound follow-up actions (delete, move, open, upload, etc.) outside quotes
    if _COMPOUND_FILE_ACTION_RE.search(cleaned_masked):
        return FileSearchParseResult(
            matched=True,
            is_compound=True,
            error_code="UNSUPPORTED_COMPOUND_COMMAND",
            reason="Unsupported compound file action. Part 4.1 supports read-only file discovery and metadata inspection only.",
        )

    # 5. Direct directory listing intent ("list Downloads", "what is inside Downloads", "list folders on Desktop")
    is_list_intent = bool(
        re.match(
            r"^(?:list|what\s+is\s+(?:in|inside)|show\s+(?:all\s+)?(?:files|folders|contents)?\s*(?:in|on|inside)?)\b",
            cleaned_masked,
            re.IGNORECASE,
        )
        and has_root_kw
        and not bool(captured)
        and not re.search(r"\b(?:larger|smaller|today|yesterday|last|past|latest|newest)\b", cleaned_masked, re.IGNORECASE)
    )

    root_id, without_root = _extract_root(cleaned_masked)

    # Explicit blocked target detection (outside quotes or raw paths like Windows folder / C:\ / ..\)
    if looks_traversal_or_system:
        raw_path_cand = cleaned_masked
        m_p = re.search(r"([a-zA-Z]:[/\\]\S+|\\\\\S+|\S*\.\.[/\\]\S*|windows\s+folder|\bc\s+drive\b)", cleaned_masked, re.IGNORECASE)
        if m_p:
            raw_path_cand = m_p.group(1)
        return FileSearchParseResult(
            matched=True,
            is_blocked_path=True,
            payload={"raw_target": raw_path_cand, "root": root_id},
            error_code="PATH_OUTSIDE_APPROVED_ROOTS",
            reason=f"Blocked unsafe or unapproved path target '{raw_path_cand}'. Only approved user directories may be searched.",
        )

    filters = _extract_filters(without_root, captured, root_id)

    if is_list_intent and "query" not in filters and "extension" not in filters and "file_type" not in filters:
        return FileSearchParseResult(
            matched=True,
            command_id="files.list_directory",
            payload={k: v for k, v in filters.items() if k in {"root", "entry_type"}},
            dry_run=dry_run,
        )

    if filters.get("latest") and "query" not in filters and "min_size_bytes" not in filters and "max_size_bytes" not in filters and "modified_window" not in filters:
        latest_payload = {
            k: v for k, v in filters.items() if k in {"root", "extension", "file_type"}
        }
        return FileSearchParseResult(
            matched=True,
            command_id="files.find_latest",
            payload=latest_payload,
            dry_run=dry_run,
        )

    return FileSearchParseResult(
        matched=True,
        command_id="files.find",
        payload=filters,
        dry_run=dry_run,
    )
