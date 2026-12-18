"""Deterministic multilingual (English, Hindi, Hinglish) command parser for Phase 04 Part 4.3."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_QUOTE_RE = re.compile(r'"[^"]*"|\'[^\']*\'')
_MASK_PREFIX = "__TXQ_"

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

_COMPOUND_TEXT_RE = re.compile(
    r"(?:\s+(?:and\s+then|then)\s+|&&|\|\||;|\s+and\s+(?:delete|remove|erase|run|execute|open|launch|upload|send|shutdown|close|kill|edit|append|replace|write|read|type)\b)",
    re.IGNORECASE,
)

_STOP_TYPING_RE = re.compile(
    r"^(?:typing\s+rok\s+do|टाइपिंग\s+रोक\s+दो|stop\s+typing)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TextCommandParseResult:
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


def _unwrap_literal(token: str, captured: list[str]) -> str:
    raw = _unmask(token, captured).strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {'"', "'"}:
        return raw[1:-1]
    return raw


def _map_root(tok: str) -> str:
    return _ROOT_MAP.get(tok.strip().lower(), tok.strip().lower())


def _split_target_spec(target_raw: str, captured: list[str], *, explicit_root: str | None = None) -> dict[str, Any]:
    txt = _unwrap_literal(target_raw, captured).strip()
    out: dict[str, Any] = {}
    if explicit_root:
        out["root"] = _map_root(explicit_root)

    # Check "file <N>"
    m_idx = re.match(r"^(?:file|result|match|item)\s+(\d+)$", txt, re.IGNORECASE)
    if m_idx:
        out["index"] = int(m_idx.group(1))
        return out

    # Check "<path> on/in <root>" or "<root> ke/mein <path>"
    m_in = re.match(rf"^(.+?)\s+(?:in|on|from)\s+{_ROOT_TOKEN}$", txt, re.IGNORECASE)
    if m_in:
        out["relative_path"] = _unwrap_literal(m_in.group(1), captured).strip()
        out["root"] = _map_root(m_in.group(2))
        return out

    m_hi = re.match(rf"^{_ROOT_TOKEN}\s+(?:mein|par|pe|ke|se|में|पर|से)\s+(.+)$", txt, re.IGNORECASE)
    if m_hi:
        out["root"] = _map_root(m_hi.group(1))
        out["relative_path"] = _unwrap_literal(m_hi.group(2), captured).strip()
        return out

    out["relative_path"] = txt
    return out


def parse_text_command(raw_or_normalized: str) -> TextCommandParseResult:
    """Parse Part 4.3 safe text file reading/editing and GUI Unicode typing commands."""
    raw = " ".join(raw_or_normalized.strip().split())
    if not raw:
        return TextCommandParseResult(matched=False)

    dry_run = False
    if raw.lower().endswith(" --dry-run"):
        dry_run = True
        cleaned = raw[: -len(" --dry-run")].strip()
    elif "--dry-run " in raw.lower():
        dry_run = True
        cleaned = re.sub(r"\s+--dry-run\b", "", raw, flags=re.IGNORECASE).strip()
    else:
        cleaned = raw

    masked, captured = _mask_quotes(cleaned)

    if _STOP_TYPING_RE.match(masked):
        return TextCommandParseResult(matched=True, is_stop_request=True, dry_run=dry_run)

    # 1. Explicit create+content Hindi pattern before compound rejection
    # "<root> mein <name> naam ki file banao aur usmein <text> likho"
    m_hi_create = re.match(
        rf"^{_ROOT_TOKEN}\s+(?:mein|par|में|पर)\s+(\S+)\s+(?:naam\s+ki\s+|नाम\s+की\s+)?(?:text\s+)?(?:file|फाइल)\s+(?:banao|create\s+karo|बनाओ)\s+(?:aur|and)\s+(?:usmein|usme|उसमें)\s+(__TXQ_\d+_)\s+(?:likho|लिखो)$",
        masked,
        re.IGNORECASE,
    )
    if m_hi_create:
        return TextCommandParseResult(
            matched=True,
            command_id="files.create_text",
            payload={
                "root": _map_root(m_hi_create.group(1)),
                "name": _unwrap_literal(m_hi_create.group(2), captured),
                "text": _unwrap_literal(m_hi_create.group(3), captured),
            },
            dry_run=dry_run,
        )

    # EN create with content: "Create a new text file summary.txt on Desktop with \"Daily summary\""
    m_en_create = re.match(
        rf"^create\s+(?:a\s+)?(?:new\s+)?text\s+file\s+(.+?)\s+(?:on|in)\s+{_ROOT_TOKEN}\s+with\s+(.+)$",
        masked,
        re.IGNORECASE,
    )
    if m_en_create:
        return TextCommandParseResult(
            matched=True,
            command_id="files.create_text",
            payload={
                "name": _unwrap_literal(m_en_create.group(1), captured),
                "root": _map_root(m_en_create.group(2)),
                "text": _unwrap_literal(m_en_create.group(3), captured),
            },
            dry_run=dry_run,
        )

    # Reject compound instructions outside quotes
    if _COMPOUND_TEXT_RE.search(masked):
        if re.search(r"\b(notes?\.txt|text|unicode|clipboard|append|replace|read|preview|type)\b", masked, re.IGNORECASE):
            return TextCommandParseResult(
                matched=True,
                is_compound=True,
                reason="Multiple or unsafe compound text actions in one command are blocked for safety.",
            )
        return TextCommandParseResult(matched=False)

    # 2. Preview / Last Edit / Confirm Replacement / Target Inspect
    if re.match(r"^(?:preview\s+(?:the\s+)?text\s+edit|show\s+edit\s+preview|text\s+preview\s+dikhao)$", masked, re.IGNORECASE):
        return TextCommandParseResult(matched=True, command_id="files.preview_edit", payload={}, dry_run=dry_run)

    if re.match(r"^(?:show\s+last\s+text\s+operation|last\s+text\s+(?:operation|edit)\s+batao|files\s+last_edit)$", masked, re.IGNORECASE):
        return TextCommandParseResult(matched=True, command_id="files.last_edit", payload={}, dry_run=dry_run)

    if re.match(r"^(?:confirm\s+(?:text\s+)?replacement|confirm\s+content\s+replace|text\s+replacement\s+confirm\s+karo)$", masked, re.IGNORECASE):
        return TextCommandParseResult(matched=True, command_id="files.replace_confirm", payload={}, dry_run=dry_run)

    m_insp = re.match(
        r"^(?:inspect\s+text\s+target\s+(?:in\s+)?(.+)|check\s+if\s+(.+?)\s+is\s+ready\s+for\s+typing)$",
        masked,
        re.IGNORECASE,
    )
    if m_insp:
        tgt = _unwrap_literal(m_insp.group(1) or m_insp.group(2), captured)
        return TextCommandParseResult(
            matched=True,
            command_id="text.inspect_target",
            payload={"target": tgt},
            dry_run=dry_run,
        )

    # 3. READ TEXT: "Read notes.txt in Documents", "Read file 1", "Documents mein notes.txt padho", "Show text from ..."
    m_read_en = re.match(
        r"^(?:read|show\s+(?:the\s+)?text\s+(?:from|in|of))\s+(.+)$",
        masked,
        re.IGNORECASE,
    )
    if m_read_en:
        spec = m_read_en.group(1)
        payload = _split_target_spec(spec, captured)
        # Do not hijack generic non-file commands like "read screen" / "read clipboard"
        rel = payload.get("relative_path", "").lower()
        if rel in {"screen", "the screen", "clipboard"}:
            return TextCommandParseResult(matched=False)
        return TextCommandParseResult(matched=True, command_id="files.read_text", payload=payload, dry_run=dry_run)

    m_read_hi = re.match(
        rf"^(?:{_ROOT_TOKEN}\s+(?:mein|par|में|पर)\s+)?(.+?)\s+(?:padho|read\s+karo|पढ़ो)$",
        masked,
        re.IGNORECASE,
    )
    if m_read_hi:
        payload = _split_target_spec(m_read_hi.group(2), captured, explicit_root=m_read_hi.group(1))
        return TextCommandParseResult(matched=True, command_id="files.read_text", payload=payload, dry_run=dry_run)

    # 4. REPLACE FULL CONTENT (confirmed): "Replace the entire content of <tgt> with <text>"
    m_rep_full = re.match(
        r"^replace\s+(?:the\s+)?(?:entire|whole|full)\s+(?:content|text)\s+of\s+(.+?)\s+with\s+(.+)$",
        masked,
        re.IGNORECASE,
    )
    if m_rep_full:
        payload = _split_target_spec(m_rep_full.group(1), captured)
        payload["text"] = _unwrap_literal(m_rep_full.group(2), captured)
        return TextCommandParseResult(matched=True, command_id="files.replace_content", payload=payload, dry_run=dry_run)

    m_rep_full_hi = re.match(
        rf"^(?:{_ROOT_TOKEN}\s+(?:mein|में)\s+)?(.+?)\s+ka\s+poora\s+(?:content|text)\s+(__TXQ_\d+_)\s+se\s+(?:replace|badlo|बदलो)(?:\s+karo)?$",
        masked,
        re.IGNORECASE,
    )
    if m_rep_full_hi:
        payload = _split_target_spec(m_rep_full_hi.group(2), captured, explicit_root=m_rep_full_hi.group(1))
        payload["text"] = _unwrap_literal(m_rep_full_hi.group(3), captured)
        return TextCommandParseResult(matched=True, command_id="files.replace_content", payload=payload, dry_run=dry_run)

    # 5. TARGETED REPLACE TEXT:
    # "Replace [first|all] <old> with <new> in <target>"
    m_rep_en = re.match(
        r"^replace\s+(?:(first|all)\s+)?(__TXQ_\d+_)\s+with\s+(__TXQ_\d+_)\s+(?:in|inside)\s+(.+)$",
        masked,
        re.IGNORECASE,
    )
    if m_rep_en:
        occ_tok = (m_rep_en.group(1) or "").lower()
        occ = "first" if occ_tok == "first" else ("all" if occ_tok == "all" else "unspecified")
        payload = _split_target_spec(m_rep_en.group(4), captured)
        payload["old_text"] = _unwrap_literal(m_rep_en.group(2), captured)
        payload["new_text"] = _unwrap_literal(m_rep_en.group(3), captured)
        payload["occurrence"] = occ
        return TextCommandParseResult(matched=True, command_id="files.replace_text", payload=payload, dry_run=dry_run)

    # Hindi: "<target> mein <old> ko <new> se badlo"
    m_rep_hi = re.match(
        rf"^(?:{_ROOT_TOKEN}\s+(?:mein|में)\s+)?(.+?)\s+(?:mein|में)\s+(__TXQ_\d+_)\s+ko\s+(__TXQ_\d+_)\s+se\s+(?:badlo|replace\s+karo|बदलो)$",
        masked,
        re.IGNORECASE,
    )
    if m_rep_hi:
        payload = _split_target_spec(m_rep_hi.group(2), captured, explicit_root=m_rep_hi.group(1))
        payload["old_text"] = _unwrap_literal(m_rep_hi.group(3), captured)
        payload["new_text"] = _unwrap_literal(m_rep_hi.group(4), captured)
        payload["occurrence"] = "unspecified"
        return TextCommandParseResult(matched=True, command_id="files.replace_text", payload=payload, dry_run=dry_run)

    # 6. APPEND TEXT:
    # "Append <text> to <target>" / "Add line <text> to <target>"
    m_app_en = re.match(
        r"^(?:append|add\s+(?:a\s+)?line)\s+(__TXQ_\d+_)\s+(?:to|in|into)\s+(.+)$",
        masked,
        re.IGNORECASE,
    )
    if m_app_en:
        payload = _split_target_spec(m_app_en.group(2), captured)
        payload["text"] = _unwrap_literal(m_app_en.group(1), captured)
        payload["append_newline"] = True
        return TextCommandParseResult(matched=True, command_id="files.append_text", payload=payload, dry_run=dry_run)

    m_app_hi = re.match(
        rf"^(?:{_ROOT_TOKEN}\s+(?:mein|में)\s+)?(.+?)\s+(?:mein|में)\s+(__TXQ_\d+_)\s+(?:jodo|append\s+karo|add\s+karo|जोड़ो)$",
        masked,
        re.IGNORECASE,
    )
    if m_app_hi:
        payload = _split_target_spec(m_app_hi.group(2), captured, explicit_root=m_app_hi.group(1))
        payload["text"] = _unwrap_literal(m_app_hi.group(3), captured)
        payload["append_newline"] = True
        return TextCommandParseResult(matched=True, command_id="files.append_text", payload=payload, dry_run=dry_run)

    # 7. INITIALIZE TEXT FILE (0-byte safe; refuses non-empty):
    # "Write <text> into <file_target>" / "Initialize <file_target> with <text>"
    m_init_en = re.match(
        r"^write\s+(__TXQ_\d+_)\s+(?:into|to|in)\s+(.+)$",
        masked,
        re.IGNORECASE,
    )
    if m_init_en:
        payload = _split_target_spec(m_init_en.group(2), captured)
        payload["text"] = _unwrap_literal(m_init_en.group(1), captured)
        return TextCommandParseResult(matched=True, command_id="files.initialize_text", payload=payload, dry_run=dry_run)

    m_init_en2 = re.match(
        r"^initialize\s+(.+?)\s+with\s+(__TXQ_\d+_)$",
        masked,
        re.IGNORECASE,
    )
    if m_init_en2:
        payload = _split_target_spec(m_init_en2.group(1), captured)
        payload["text"] = _unwrap_literal(m_init_en2.group(2), captured)
        return TextCommandParseResult(matched=True, command_id="files.initialize_text", payload=payload, dry_run=dry_run)

    # "<filename_with_ext> mein <text> likho" (distinct from "notepad mein ... likho")
    m_init_hi = re.match(
        rf"^(?:{_ROOT_TOKEN}\s+(?:mein|में)\s+)?([^\s]+\.(?:txt|md|py|js|ts|html|css|json|java))\s+(?:mein|में)\s+(__TXQ_\d+_)\s+(?:likho|लिखो)$",
        masked,
        re.IGNORECASE,
    )
    if m_init_hi:
        payload = _split_target_spec(m_init_hi.group(2), captured, explicit_root=m_init_hi.group(1))
        payload["text"] = _unwrap_literal(m_init_hi.group(3), captured)
        return TextCommandParseResult(matched=True, command_id="files.initialize_text", payload=payload, dry_run=dry_run)

    # 8. GUI UNICODE TYPING (`text.type`) - distinct from Part 2.3 `type "..." into notepad` & `notepad mein "..." likho`
    # a) Clipboard paste explicit: "Use clipboard paste to type <text> into <target>"
    m_clip = re.match(
        r"^use\s+clipboard(?:\s+paste)?\s+to\s+type\s+(__TXQ_\d+_)\s+(?:into|in)\s+(.+)$",
        masked,
        re.IGNORECASE,
    )
    if m_clip:
        return TextCommandParseResult(
            matched=True,
            command_id="text.type",
            payload={
                "text": _unwrap_literal(m_clip.group(1), captured),
                "target": _unwrap_literal(m_clip.group(2), captured),
                "use_clipboard_fallback": True,
            },
            dry_run=dry_run,
        )

    # b) "Type unicode/multiline <text> into <target>"
    m_uni_en = re.match(
        r"^(?:type|insert)\s+(?:unicode|multiline)(?:\s+text)?\s+(__TXQ_\d+_)\s+(?:into|in)\s+(.+)$",
        masked,
        re.IGNORECASE,
    )
    if m_uni_en:
        lit = _unwrap_literal(m_uni_en.group(1), captured)
        if "multiline" in masked.lower():
            lit = lit.replace("\\n", "\n")
        return TextCommandParseResult(
            matched=True,
            command_id="text.type",
            payload={
                "text": lit,
                "target": _unwrap_literal(m_uni_en.group(2), captured),
            },
            dry_run=dry_run,
        )

    # c) Hinglish "<target> mein <text> [unicode] type karo"
    m_uni_hi = re.match(
        r"^(.+?)\s+(?:mein|में)\s+(__TXQ_\d+_)\s+(?:unicode\s+)?(?:type\s+karo|टाइप\s+करो)$",
        masked,
        re.IGNORECASE,
    )
    if m_uni_hi:
        return TextCommandParseResult(
            matched=True,
            command_id="text.type",
            payload={
                "target": _unwrap_literal(m_uni_hi.group(1), captured),
                "text": _unwrap_literal(m_uni_hi.group(2), captured),
            },
            dry_run=dry_run,
        )

    return TextCommandParseResult(matched=False)
