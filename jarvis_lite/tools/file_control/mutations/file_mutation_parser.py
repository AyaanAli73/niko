"""Deterministic multilingual (English, Hindi, Hinglish) parser for safe file creation and renaming."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_QUOTE_RE = re.compile(r'"[^"]*"|\'[^\']*\'')
_MASK_PREFIX = "__FMQ_"

_ROOT_TOKEN = r"(desktop|desk|documents?|docs|downloads?|डेस्कटॉप|डॉक्यूमेंट्स|डाउनलोड्स)"
_ROOT_MAP = {
    "desktop": "desktop",
    "desk": "desktop",
    "डेस्कटॉप": "desktop",
    "documents": "documents",
    "document": "documents",
    "docs": "documents",
    "डॉक्यूमेंट्स": "documents",
    "downloads": "downloads",
    "download": "downloads",
    "डाउनलोड्स": "downloads",
}

_ORDINAL_TO_INDEX: dict[str, int] = {
    "first": 1,
    "1st": 1,
    "pehli": 1,
    "pehla": 1,
    "पहली": 1,
    "दूसरी": 2,
    "dusri": 2,
    "dusra": 2,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "teesri": 3,
    "तीसरी": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
}

_COMPOUND_MUTATION_RE = re.compile(
    r"(?:\s+(?:and\s+then|then)\s+|&&|\|\||;|,\s*(?:add|create|run|delete|remove|edit|open)\b|\s+and\s+(?:add|delete|remove|erase|run|execute|open|launch|edit|write|upload|send|create|rename)\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FileMutationParseResult:
    matched: bool
    command_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False
    is_compound: bool = False
    is_stop_request: bool = False
    missing_info_message: str | None = None
    reason: str | None = None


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


def _map_root(tok: str) -> str:
    return _ROOT_MAP.get(tok.strip().lower(), tok.strip().lower())


def parse_file_mutation_command(raw_or_normalized: str) -> FileMutationParseResult:
    """Parse typed commands for Part 4.2 folder creation, empty file creation, and same-parent renaming."""
    text = raw_or_normalized.strip()
    if not text:
        return FileMutationParseResult(matched=False)

    masked, captured = _mask_quotes(text)

    dry_run = False
    m_dry = re.search(r"(?:^|\s)--dry-run(?=\s|$)", masked, re.IGNORECASE)
    if m_dry:
        dry_run = True
        masked = (masked[: m_dry.start()] + " " + masked[m_dry.end() :]).strip()

    cleaned = " ".join(masked.split())

    # 1. Stop / cancellation commands for file creation
    if re.match(
        r"^(?:jarvis\s+)?(?:file\s+creation\s+rok\s+do|stop\s+file\s+(?:creation|mutation)|फाइल\s+बनाने\s+का\s+काम\s+रोक\s+दो)$",
        cleaned,
        re.IGNORECASE,
    ):
        return FileMutationParseResult(matched=True, command_id="automation.stop", is_stop_request=True)

    # 2. Utility & Confirmation commands
    if re.match(
        r"^(?:show\s+last\s+file\s+operation|last\s+file\s+operation(?:\s+batao)?|last\s+file\s+mutation)$",
        cleaned,
        re.IGNORECASE,
    ):
        return FileMutationParseResult(matched=True, command_id="files.last_mutation", dry_run=dry_run)

    if re.match(
        r"^(?:check\s+folder\s+creation|check\s+file\s+mutations|file\s+mutation\s+capabilities)$",
        cleaned,
        re.IGNORECASE,
    ):
        return FileMutationParseResult(matched=True, command_id="files.mutation_capabilities", dry_run=dry_run)

    if re.match(
        r"^(?:confirm\s+(?:file|folder)\s+rename|yes\s+confirm\s+rename|haan\s+rename\s+kar\s+do)$",
        cleaned,
        re.IGNORECASE,
    ):
        return FileMutationParseResult(matched=True, command_id="files.rename_confirm", dry_run=dry_run)

    # 3. Missing info prompt: "create a folder", "naya folder create karo"
    if re.match(r"^(?:create\s+(?:a\s+)?folder|naya\s+folder\s+(?:create\s+karo|banao))$", cleaned, re.IGNORECASE):
        return FileMutationParseResult(
            matched=True,
            command_id="files.create_folder",
            dry_run=dry_run,
            missing_info_message="Sir, kaunse approved root (Desktop/Documents/Downloads) mein aur kis naam ka folder banana hai?",
        )

    # Reject compound instructions strictly outside quotes before creating or renaming
    if _COMPOUND_MUTATION_RE.search(cleaned):
        if re.search(
            r"\b(?:folder|file|rename|create|banao|karo)\b|फोल्डर|फाइल",
            cleaned,
            re.IGNORECASE,
        ):
            return FileMutationParseResult(
                matched=True,
                is_compound=True,
                reason="Unsupported compound filesystem instruction. Part 4.2 executes one creation or rename operation at a time.",
            )

    # 4. FOLDER CREATION patterns
    folder_patterns: tuple[tuple[re.Pattern[str], str, int, int, int | None], ...] = (
        # EN: create [a] folder [named] <name> in <parent> on/in <root>
        (
            re.compile(rf"^create\s+(?:a\s+)?folder\s+(?:named\s+)?(.+?)\s+(?:in|inside)\s+(.+?)\s+(?:on|in)\s+{_ROOT_TOKEN}$", re.IGNORECASE),
            "fixed",
            3,
            1,
            2,
        ),
        # EN: create [a] folder [named] <name> on/in <root>
        (
            re.compile(rf"^create\s+(?:a\s+)?folder\s+(?:named\s+)?(.+?)\s+(?:on|in)\s+{_ROOT_TOKEN}$", re.IGNORECASE),
            "fixed",
            2,
            1,
            None,
        ),
        # Hinglish/Hindi: <root> par/mein <name> [naam ka / नाम का] folder/फोल्डर banao/बनाओ
        (
            re.compile(rf"^{_ROOT_TOKEN}\s+(?:par|pe|mein|पर|में)\s+(.+?)\s+(?:naam\s+ka\s+|नाम\s+का\s+)?(?:folder|फोल्डर)\s+(?:banao|create\s+karo|बनाओ)$", re.IGNORECASE),
            "fixed",
            1,
            2,
            None,
        ),
    )
    for pat, _, r_grp, n_grp, p_grp in folder_patterns:
        m = pat.match(cleaned)
        if m:
            root_id = _map_root(m.group(r_grp))
            name_val = _unwrap_quotes(_unmask(m.group(n_grp), captured)).strip()
            payload: dict[str, Any] = {"root": root_id, "name": name_val}
            if p_grp is not None:
                payload["relative_parent"] = _unwrap_quotes(_unmask(m.group(p_grp), captured)).strip()
            return FileMutationParseResult(matched=True, command_id="files.create_folder", payload=payload, dry_run=dry_run)

    # 5. EMPTY FILE CREATION patterns
    # 5a. "<root> ke <subpath> folder mein <name> banao"
    m_sub_hi = re.match(
        rf"^{_ROOT_TOKEN}\s+ke\s+(.+?)\s+(?:folder\s+)?mein\s+(.+?)\s+(?:file\s+)?(?:banao|create\s+karo|बनाओ)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_sub_hi:
        return FileMutationParseResult(
            matched=True,
            command_id="files.create_file",
            payload={
                "root": _map_root(m_sub_hi.group(1)),
                "relative_parent": _unwrap_quotes(_unmask(m_sub_hi.group(2), captured)).strip(),
                "name": _unwrap_quotes(_unmask(m_sub_hi.group(3), captured)).strip(),
            },
            dry_run=dry_run,
        )

    # 5b. "<root> mein <name> naam ki text file banao" / "<root> में <name> नाम की टेक्स्ट फाइल बनाओ"
    m_txt_hi = re.match(
        rf"^{_ROOT_TOKEN}\s+(?:par|pe|mein|पर|में)\s+(.+?)\s+(?:naam\s+ki\s+|नाम\s+की\s+)?(?:text\s+file|टेक्स्ट\s+फाइल)\s+(?:banao|create\s+karo|बनाओ)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_txt_hi:
        return FileMutationParseResult(
            matched=True,
            command_id="files.create_file",
            payload={
                "root": _map_root(m_txt_hi.group(1)),
                "name": _unwrap_quotes(_unmask(m_txt_hi.group(2), captured)).strip(),
                "default_text_extension": ".txt",
            },
            dry_run=dry_run,
        )

    # 5c. "create a text file named <name> in <root>"
    m_txt_en = re.match(
        rf"^create\s+(?:an?\s+(?:empty\s+)?)?text\s+file\s+(?:named\s+)?(.+?)\s+(?:in|on)\s+{_ROOT_TOKEN}$",
        cleaned,
        re.IGNORECASE,
    )
    if m_txt_en:
        return FileMutationParseResult(
            matched=True,
            command_id="files.create_file",
            payload={
                "root": _map_root(m_txt_en.group(2)),
                "name": _unwrap_quotes(_unmask(m_txt_en.group(1), captured)).strip(),
                "default_text_extension": ".txt",
            },
            dry_run=dry_run,
        )

    # 5d. "create [a] file [named] <name> in/on <parent> on <root>" OR "create <name> in <subpath_or_root>"
    m_file_en_nested = re.match(
        rf"^create\s+(?:(?:an?\s+)?file\s+(?:named\s+)?)?(.+?)\s+(?:in|inside)\s+(.+?)\s+(?:on|in)\s+{_ROOT_TOKEN}$",
        cleaned,
        re.IGNORECASE,
    )
    if m_file_en_nested:
        return FileMutationParseResult(
            matched=True,
            command_id="files.create_file",
            payload={
                "root": _map_root(m_file_en_nested.group(3)),
                "relative_parent": _unwrap_quotes(_unmask(m_file_en_nested.group(2), captured)).strip(),
                "name": _unwrap_quotes(_unmask(m_file_en_nested.group(1), captured)).strip(),
            },
            dry_run=dry_run,
        )

    m_file_en = re.match(
        rf"^create\s+(?:(?:an?\s+)?file\s+(?:named\s+)?)?(.+?)\s+(?:in|on)\s+{_ROOT_TOKEN}$",
        cleaned,
        re.IGNORECASE,
    )
    if m_file_en:
        return FileMutationParseResult(
            matched=True,
            command_id="files.create_file",
            payload={
                "root": _map_root(m_file_en.group(2)),
                "name": _unwrap_quotes(_unmask(m_file_en.group(1), captured)).strip(),
            },
            dry_run=dry_run,
        )

    # 5e. "create <name> in <FolderName>" (e.g. "create main.py in Projects" -> resolves root from single approved root or asks)
    m_file_amb_dir = re.match(
        r"^create\s+(?:(?:an?\s+)?file\s+(?:named\s+)?)?([^\s/\\]+\.[A-Za-z0-9]{1,10})\s+in\s+(.+)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_file_amb_dir:
        return FileMutationParseResult(
            matched=True,
            command_id="files.create_file",
            payload={
                "relative_parent": _unwrap_quotes(_unmask(m_file_amb_dir.group(2), captured)).strip(),
                "name": _unwrap_quotes(_unmask(m_file_amb_dir.group(1), captured)).strip(),
            },
            dry_run=dry_run,
        )

    # 5f. "<root> mein <name> [file] banao"
    m_file_hi = re.match(
        rf"^{_ROOT_TOKEN}\s+(?:par|pe|mein|पर|में)\s+(.+?)(?:\s+file)?\s+(?:banao|create\s+karo|बनाओ)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_file_hi:
        return FileMutationParseResult(
            matched=True,
            command_id="files.create_file",
            payload={
                "root": _map_root(m_file_hi.group(1)),
                "name": _unwrap_quotes(_unmask(m_file_hi.group(2), captured)).strip(),
            },
            dry_run=dry_run,
        )

    # 5g. Generic "create a file named ..." without root -> prompt cleanly
    m_file_no_root = re.match(
        r"^create\s+(?:(?:an?\s+(?:empty\s+)?)?(?:text\s+)?file\s+(?:named\s+)?)(.+)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_file_no_root:
        fname = _unwrap_quotes(_unmask(m_file_no_root.group(1), captured)).strip()
        return FileMutationParseResult(
            matched=True,
            command_id="files.create_file",
            payload={"name": fname},
            dry_run=dry_run,
            missing_info_message=f"Sir, '{fname}' kis approved folder (Desktop/Documents/Downloads) mein create karna hai?",
        )

    # 6. FOLDER RENAME patterns
    m_ren_fld_en = re.match(
        rf"^rename\s+folder\s+(.+?)\s+to\s+(.+?)(?:\s+(?:in|on)\s+{_ROOT_TOKEN})?$",
        cleaned,
        re.IGNORECASE,
    )
    if m_ren_fld_en:
        pl: dict[str, Any] = {
            "source_relative_path": _unwrap_quotes(_unmask(m_ren_fld_en.group(1), captured)).strip(),
            "new_name": _unwrap_quotes(_unmask(m_ren_fld_en.group(2), captured)).strip(),
        }
        if m_ren_fld_en.group(3):
            pl["root"] = _map_root(m_ren_fld_en.group(3))
        return FileMutationParseResult(matched=True, command_id="files.rename_folder", payload=pl, dry_run=dry_run)

    m_ren_fld_hi = re.match(
        rf"^(?:{_ROOT_TOKEN}\s+(?:ke|ki|par|mein)\s+)?(.+?)\s+(?:folder|फोल्डर)\s+(?:ka\s+naam|का\s+नाम)\s+(.+?)\s+(?:kar\s+do|karo|rakh\s+do|कर\s+दो|करो)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_ren_fld_hi:
        pl = {
            "source_relative_path": _unwrap_quotes(_unmask(m_ren_fld_hi.group(2), captured)).strip(),
            "new_name": _unwrap_quotes(_unmask(m_ren_fld_hi.group(3), captured)).strip(),
        }
        if m_ren_fld_hi.group(1):
            pl["root"] = _map_root(m_ren_fld_hi.group(1))
        return FileMutationParseResult(matched=True, command_id="files.rename_folder", payload=pl, dry_run=dry_run)

    # 7. FILE RENAME patterns (snapshot ordinal/index FIRST, then named path)
    # EN ordinal/index: "rename file 2 to notes.txt"
    m_ren_idx_en = re.match(
        r"^rename\s+(?:file|item|result)\s+(\d+|first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)\s+to\s+(.+)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_ren_idx_en:
        tok = m_ren_idx_en.group(1).lower()
        idx_val = int(tok) if tok.isdigit() else _ORDINAL_TO_INDEX[tok]
        return FileMutationParseResult(
            matched=True,
            command_id="files.rename_file",
            payload={
                "index": idx_val,
                "new_name": _unwrap_quotes(_unmask(m_ren_idx_en.group(2), captured)).strip(),
            },
            dry_run=dry_run,
        )

    # HI/Hinglish ordinal: "second file ka naam notes.txt kar do" / "दूसरी फाइल का नाम project.txt कर दो"
    m_ren_idx_hi = re.match(
        r"^(first|1st|pehli|पहली|second|2nd|dusri|दूसरी|third|3rd|teesri|तीसरी|fourth|4th|fifth|5th|\d+)\s+(?:number\s+)?(?:file|फाइल)\s+(?:ka\s+naam|का\s+नाम)\s+(.+?)\s+(?:kar\s+do|karo|rakh\s+do|कर\s+दो|करो)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_ren_idx_hi:
        tok = m_ren_idx_hi.group(1).lower()
        idx_val = int(tok) if tok.isdigit() else _ORDINAL_TO_INDEX[tok]
        return FileMutationParseResult(
            matched=True,
            command_id="files.rename_file",
            payload={
                "index": idx_val,
                "new_name": _unwrap_quotes(_unmask(m_ren_idx_hi.group(2), captured)).strip(),
            },
            dry_run=dry_run,
        )

    # EN named file: "rename report.txt to project.txt in Documents"
    m_ren_en = re.match(
        rf"^rename\s+(?:file\s+)?(.+?)\s+to\s+(.+?)(?:\s+(?:in|on)\s+{_ROOT_TOKEN})?$",
        cleaned,
        re.IGNORECASE,
    )
    if m_ren_en:
        pl = {
            "source_relative_path": _unwrap_quotes(_unmask(m_ren_en.group(1), captured)).strip(),
            "new_name": _unwrap_quotes(_unmask(m_ren_en.group(2), captured)).strip(),
        }
        if m_ren_en.group(3):
            pl["root"] = _map_root(m_ren_en.group(3))
        return FileMutationParseResult(matched=True, command_id="files.rename_file", payload=pl, dry_run=dry_run)

    # HI/Hinglish named file: "report.txt ka naam project.txt kar do"
    m_ren_hi = re.match(
        rf"^(?:{_ROOT_TOKEN}\s+(?:ke|ki|par|mein)\s+)?(.+?)\s+(?:file\s+)?(?:ka\s+naam|का\s+नाम)\s+(.+?)\s+(?:kar\s+do|karo|rakh\s+do|कर\s+दो|करो)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_ren_hi:
        pl = {
            "source_relative_path": _unwrap_quotes(_unmask(m_ren_hi.group(2), captured)).strip(),
            "new_name": _unwrap_quotes(_unmask(m_ren_hi.group(3), captured)).strip(),
        }
        if m_ren_hi.group(1):
            pl["root"] = _map_root(m_ren_hi.group(1))
        return FileMutationParseResult(matched=True, command_id="files.rename_file", payload=pl, dry_run=dry_run)

    return FileMutationParseResult(matched=False)
