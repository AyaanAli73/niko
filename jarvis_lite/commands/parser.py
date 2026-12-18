"""Deterministic Windows-safe command parser."""

from __future__ import annotations

import json
import re

from jarvis_lite.commands.models import ParsedCommand
from jarvis_lite.tools.browser_control.media_tab_parser import parse_browser_media_or_tab_command
from jarvis_lite.tools.browser_control.search.search_parser import parse_search_command
from jarvis_lite.tools.document_control.document_command_parser import parse_document_command
from jarvis_lite.tools.file_control.editing.text_command_parser import parse_text_command
from jarvis_lite.tools.file_control.file_search_parser import parse_file_search_command
from jarvis_lite.tools.file_control.mutations.file_mutation_parser import (
    parse_file_mutation_command,
)
from jarvis_lite.tools.workflow_control.workflow_command_parser import (
    parse_workflow_command,
)

_NEGATION_PREFIX_RE = re.compile(
    r"^(?:do\s+not|don't|dont|never|mat|nahi|na)\s+",
    re.IGNORECASE,
)
_NEGATION_HINDI_RE = re.compile(
    r"(?:\b(?:mat\s+karo|nahi\s+karna|band\s+mat\s+karo|mat\s+band\s+karo|mat\s+kholo|open\s+mat\s+karo|minimize\s+mat\s+karna|mat\s+likho|mat\s+type\s+karo|mat\s+dabao|mat\s+press\s+karo|mat\s+click\s+karo|mat\s+badhao|mat\s+kam\s+karo|mat\s+mute\s+karo|mat\s+unmute\s+karo|pause\s+mat\s+karo|mat\s+roko|mat\s+chalao|mat\s+dhundo|mat\s+khojo|mat\s+banao|rename\s+mat\s+karo)\b|मत\s*खोलो|मत\s*बंद\s*करो|बंद\s*मत\s*करो|मत\s*करो|नहीं\s*करना|मत\s*लिखो|मत\s*बढ़ाओ|मत\s*कम\s*करो|मत\s*रोको|मत\s*चलाओ|मत\s*खोजो|मत\s*ढूंढो|मत\s*बनाओ)",
    re.IGNORECASE,
)
_COMPOUND_RE = re.compile(
    r"(?:\s+(?:and\s+then|then)\s+|&&|\|\||;|\s+and\s+(?:open|launch|start|close|minimize|maximize|restore|focus|move|resize|snap|search|shut\s*down|shutdown|type|click|create|play|pause|mute|reload|exit|clear|delete|remove|rename|upload|send)\b)",
    re.IGNORECASE,
)
_SUFFIX_OPEN_RE = re.compile(
    r"^(.+?)\s+(?:open\s+kar\s+do|open\s+karo|chalu\s+karo|kholo|खोलो)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_STATUS_QUERY_RE = re.compile(
    r"^(?:is\s+(.+?)\s+running|(.+?)\s+installed\s+hai\s+kya|(.+?)\s+status)$",
    re.IGNORECASE,
)
_MOVE_TO_MON_RE = re.compile(
    r"^(?:move\s+(.+?)\s+to\s+(?:monitor\s+|primary\s+monitor)(.+)?|(.+?)\s+(?:second|2nd)\s+monitor\s+par\s+le\s+jao)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_MOVE_XY_RE = re.compile(
    r"^move\s+(.+?)\s+to\s+(-?\d+)\s+(-?\d+)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_RESIZE_WH_RE = re.compile(
    r"^(.+?)\s+ka\s+size\s+(\d+)\s+by\s+(\d+)\s+karo(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_CENTER_RE = re.compile(
    r"^center\s+(.+?)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_PLACE_HINDI_RE = re.compile(
    r"^(.+?)\s+(left|right)\s+(?:half|side)\s+mein\s+rakho(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_WIN_SUFFIX_ACTION_RE = re.compile(
    r"^(.+?)\s+(?:(saamne\s+lao|par\s+switch\s+karo|dikhao|सामने\s+लाओ)|(minimize\s+karo|minimize\s+kar\s+do|chhota\s+karo|मिनिमाइज़\s+करो)|(maximize\s+karo|bada\s+kar\s+do|मैक्सिमाइज़\s+करो)|(normal\s+size\s+karo|normal\s+karo|restore\s+karo)|(band\s+karo|close\s+kar\s+do|band\s+kar\s+do)|windows\s+dikhao)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_TYPE_QUOTED_RE = re.compile(
    r'^type\s+(["\'])(.+)\1\s+(?:into|in)\s+(.+?)(?:\s+(--dry-run))?$',
    re.IGNORECASE,
)
_TYPE_HINDI_QUOTED_RE = re.compile(
    r'^(.+?)\s+mein\s+(["\'])(.+)\2\s+(?:likho|type\s+karo|लिखो)(?:\s+(--dry-run))?$',
    re.IGNORECASE,
)
_TYPE_UNQUOTED_RE = re.compile(
    r"^type\s+(.+?)\s+(?:into|in)\s+(.+?)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_PRESS_IN_RE = re.compile(
    r"^press\s+(.+?)(?:\s+(\d+)\s+(?:times|time))?\s+(?:in|on)\s+(.+?)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_PRESS_HINDI_RE = re.compile(
    r"^(.+?)\s+mein\s+(\S+)(?:\s+(\d+)\s+(?:baar|times|time))?\s+(?:press\s+karo|dabao|दबाओ)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_SCROLL_HINDI_RE = re.compile(
    r"^(?:(.+?)\s+mein\s+)?(upar|neeche|left|right)\s+(\d+\s+)?scroll\s+karo(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_MOUSE_HINDI_POS_RE = re.compile(
    r"^(?:mouse|cursor)\s+(?:kahan\s+hai|position\s+batao)$",
    re.IGNORECASE,
)
_VOLUME_SET_RE = re.compile(
    r"^(?:(?:set\s+)?(?:system\s+)?(?:volume|sound|वॉल्यूम)\s+(?:to\s+)?(-?\d+(?:\.\d+)?|nan|inf|-inf)(?:\s*%|\s*percent|\s*प्रतिशत)?(?:\s+(?:set\s+karo|kar\s+do|karo|करो))?)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_VOLUME_REL_HINDI_RE = re.compile(
    r"^(?:(?:system\s+)?(?:volume|sound|awaaz|आवाज़)\s+(?:thodi\s+|thoda\s+)?(?:(\d+)\s*(?:%|percent|प्रतिशत)?\s+)?)?(badhao|kam\s+kar\s+do|kam\s+karo|कम\s*करो|बढ़ाओ)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_BRIGHTNESS_SET_RE = re.compile(
    r"^(?:(?:display\s+(\S+)\s+)?(?:set\s+)?(?:screen\s+|display\s+)?(?:brightness|ब्राइटनेस)\s+(?:to\s+)?(-?\d+(?:\.\d+)?)(?:\s*%|\s*percent|\s*प्रतिशत)?(?:\s+(?:kar\s+do|karo|करो))?)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_BRIGHTNESS_REL_HINDI_RE = re.compile(
    r"^(?:(?:screen\s+|display\s+|brightness\s+)?(?:thoda\s+)?(?:(\d+)\s*(?:%|percent)?\s+)?(?:bright\s+karo|kam\s+karo|badhao|ब्राइटनेस\s*बढ़ाओ))(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_MEDIA_TARGET_RE = re.compile(
    r"^(play|pause|resume)\s+(?!a\s+video\b)(.+?)(?:\s+(--dry-run))?$",
    re.IGNORECASE,
)
_KNOWN_WEBSITE_ALIASES = frozenset({"google", "youtube", "github", "wikipedia", "gmail", "stackoverflow"})
_URL_SCHEME_LIKE_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:", re.IGNORECASE)
_DOMAIN_LIKE_RE = re.compile(
    r"^(?:[A-Za-z0-9\-]+\.[A-Za-z]{2,}(?::\d{1,5})?(?:[/?#].*)?|(?:localhost|127\.0\.0\.1)(?::\d{1,5})?(?:[/?#].*)?)$",
    re.IGNORECASE,
)


_EXECUTABLE_OR_LOCAL_EXTS = frozenset(
    {"exe", "bat", "cmd", "ps1", "vbs", "msi", "dll", "scr", "lnk", "py", "toml", "json", "txt", "log"}
)


def _looks_like_web_target(token: str) -> bool:
    low = token.strip().lower()
    if low in _KNOWN_WEBSITE_ALIASES:
        return True
    if _URL_SCHEME_LIKE_RE.match(low):
        # Avoid Windows drive letters like C:\foo
        if len(low) >= 3 and low[1] == ":" and low[2] in {"\\", "/"}:
            return False
        return True
    if not _DOMAIN_LIKE_RE.match(low):
        return False
    host_part = low.split("/", 1)[0].split("?", 1)[0].split(":", 1)[0]
    tld = host_part.rsplit(".", 1)[-1] if "." in host_part else ""
    if tld in _EXECUTABLE_OR_LOCAL_EXTS:
        return False
    return True


def tokenize_windows_safe(text: str) -> list[str]:
    """Split text into tokens respecting quotes while preserving Windows backslashes."""
    tokens: list[str] = []
    current: list[str] = []
    quote_char: str | None = None

    for ch in text:
        if quote_char:
            if ch == quote_char:
                quote_char = None
            else:
                current.append(ch)
        elif ch in {'"', "'"}:
            quote_char = ch
        elif ch.isspace():
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(ch)

    if current:
        tokens.append("".join(current))
    return tokens


def parse_command(
    raw_text: str,
    normalized_text: str,
    matchable_phrases: list[str],
) -> ParsedCommand:
    """Parse normalized text into matched phrase, flags, positional args, and safety flags."""
    lowered = normalized_text.lower()

    # Check negation and compound operators strictly outside quoted strings
    unquoted = re.sub(r'"[^"]*"|\'[^\']*\'', "", normalized_text)
    unquoted_lower = unquoted.lower()

    if _NEGATION_PREFIX_RE.match(unquoted_lower) or _NEGATION_HINDI_RE.search(unquoted_lower):
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            is_negated=True,
        )

    txt_res = parse_text_command(normalized_text)
    if txt_res.matched:
        t_flags = ("--dry-run",) if txt_res.dry_run else ()
        if txt_res.is_stop_request:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="automation stop",
            )
        if txt_res.is_compound:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="compound file command",
                positional_args=(txt_res.reason or "",),
            )
        t_payload = dict(txt_res.payload)
        if txt_res.missing_info_message:
            t_payload["__missing_info__"] = txt_res.missing_info_message
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase=txt_res.command_id.replace(".", " "),
            positional_args=(json.dumps(t_payload, ensure_ascii=False),) if t_payload else (),
            flags=t_flags,
        )

    wf_res = parse_workflow_command(normalized_text)
    if wf_res.matched:
        w_flags = ("--dry-run",) if wf_res.dry_run else ()
        if wf_res.is_negated:
            return ParsedCommand(raw_text=raw_text, normalized_text=normalized_text, is_negated=True)
        if wf_res.is_stop_request:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="automation stop",
            )
        if wf_res.is_compound:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="compound file command",
                positional_args=(wf_res.reason or "",),
            )
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase=wf_res.command_id.replace(".", " "),
            positional_args=(json.dumps(wf_res.payload, ensure_ascii=False),) if wf_res.payload else (),
            flags=w_flags,
        )

    mut_res = parse_file_mutation_command(normalized_text)
    if mut_res.matched:
        m_flags = ("--dry-run",) if mut_res.dry_run else ()
        if mut_res.is_stop_request:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="automation stop",
            )
        if mut_res.is_compound:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="compound file command",
                positional_args=(mut_res.reason or "",),
            )
        payload = dict(mut_res.payload)
        if mut_res.missing_info_message:
            payload["__missing_info__"] = mut_res.missing_info_message
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase=mut_res.command_id.replace(".", " "),
            positional_args=(json.dumps(payload, ensure_ascii=False),) if payload else (),
            flags=m_flags,
        )

    file_res = parse_file_search_command(normalized_text)
    if file_res.matched:
        f_flags = ("--dry-run",) if file_res.dry_run else ()
        if file_res.is_compound:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="compound file command",
                positional_args=(file_res.reason or "",),
            )
        if file_res.is_blocked_path:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="blocked file path",
                positional_args=(file_res.reason or "",),
            )
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase=file_res.command_id.replace(".", " "),
            positional_args=(json.dumps(file_res.payload, ensure_ascii=False),) if file_res.payload else (),
            flags=f_flags,
        )

    doc_res = parse_document_command(normalized_text)
    if doc_res.matched:
        d_flags = ("--dry-run",) if doc_res.dry_run else ()
        if doc_res.is_stop_request:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="automation stop",
            )
        if doc_res.is_compound:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="compound file command",
                positional_args=(doc_res.reason or "",),
            )
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase=doc_res.command_id.replace(".", " "),
            positional_args=(json.dumps(doc_res.payload, ensure_ascii=False),) if doc_res.payload else (),
            flags=d_flags,
        )

    search_res = parse_search_command(normalized_text)
    if search_res.matched:
        s_flags: list[str] = []
        if search_res.dry_run:
            s_flags.append("--dry-run")
        if search_res.browser_mode == "default":
            s_flags.append("--default")
        if search_res.is_negated:
            return ParsedCommand(raw_text=raw_text, normalized_text=normalized_text, is_negated=True)
        if search_res.is_future_result_selection:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="future browser interaction",
            )
        if search_res.is_compound or search_res.is_ambiguous_provider:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="compound search",
                positional_args=(search_res.reason or "",),
            )
        if search_res.is_missing_query:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="search prompt",
                positional_args=(search_res.provider_id or "", search_res.reason or ""),
            )
        if search_res.command_kind == "last_search":
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="last search",
                positional_args=(search_res.provider_id,) if search_res.provider_id else (),
            )
        if search_res.command_kind == "repeat_search":
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="repeat last search",
                flags=tuple(s_flags),
            )
        if search_res.command_kind == "clear_search":
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="clear search context",
            )
        if search_res.command_kind == "search":
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="browser search",
                positional_args=(search_res.provider_id or "default", search_res.query or ""),
                flags=tuple(s_flags),
            )

    if _COMPOUND_RE.search(unquoted):
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            is_compound=True,
        )

    bm_tab_parsed = parse_browser_media_or_tab_command(raw_text, normalized_text)
    if bm_tab_parsed is not None:
        return bm_tab_parsed

    # Exact quoted/multilingual typing patterns before generic prefix tokenization
    tq_m = _TYPE_QUOTED_RE.match(normalized_text)
    if tq_m:
        dry = tq_m.group(4)
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase="type text",
            positional_args=(tq_m.group(3).strip(), tq_m.group(2)),
            flags=(dry.lower(),) if dry else (),
        )

    th_m = _TYPE_HINDI_QUOTED_RE.match(normalized_text)
    if th_m:
        dry = th_m.group(4)
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase="type text",
            positional_args=(th_m.group(1).strip(), th_m.group(3)),
            flags=(dry.lower(),) if dry else (),
        )

    tu_m = _TYPE_UNQUOTED_RE.match(normalized_text)
    if tu_m:
        dry = tu_m.group(3)
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase="type text",
            positional_args=(tu_m.group(2).strip(), tu_m.group(1).strip()),
            flags=(dry.lower(),) if dry else (),
        )

    pr_m = _PRESS_IN_RE.match(normalized_text)
    if pr_m:
        key_expr = pr_m.group(1).strip()
        cnt = pr_m.group(2)
        target = pr_m.group(3).strip()
        dry = pr_m.group(4)
        flags_t = (dry.lower(),) if dry else ()
        if "+" in key_expr:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="press shortcut",
                positional_args=(target, key_expr),
                flags=flags_t,
            )
        args_t = (target, key_expr, cnt) if cnt else (target, key_expr)
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase="repeat key" if cnt else "press key",
            positional_args=args_t,
            flags=flags_t,
        )

    ph_m = _PRESS_HINDI_RE.match(normalized_text)
    if ph_m:
        target = ph_m.group(1).strip()
        key_expr = ph_m.group(2).strip()
        cnt = ph_m.group(3)
        dry = ph_m.group(4)
        flags_t = (dry.lower(),) if dry else ()
        if "+" in key_expr:
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="press shortcut",
                positional_args=(target, key_expr),
                flags=flags_t,
            )
        args_t = (target, key_expr, cnt) if cnt else (target, key_expr)
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase="repeat key" if cnt else "press key",
            positional_args=args_t,
            flags=flags_t,
        )

    mt_m = _MEDIA_TARGET_RE.match(normalized_text)
    if mt_m:
        verb, target, dry = mt_m.group(1).lower(), mt_m.group(2).strip(), mt_m.group(3)
        cmd_p = "pause media" if verb == "pause" else "play music"
        args_t = () if target.lower() in {"music", "media", "gaana"} else (target,)
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase=cmd_p,
            positional_args=args_t,
            flags=(dry.lower(),) if dry else (),
        )

    vs_m = _VOLUME_SET_RE.match(normalized_text)
    if vs_m:
        dry = vs_m.group(2)
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase="set volume",
            positional_args=(vs_m.group(1),),
            flags=(dry.lower(),) if dry else (),
        )

    vr_m = _VOLUME_REL_HINDI_RE.match(normalized_text)
    if vr_m and ("volume" in lowered or "sound" in lowered or "awaaz" in lowered or "आवाज़" in lowered):
        step = vr_m.group(1)
        verb = vr_m.group(2).lower()
        dry = vr_m.group(3)
        cmd_p = "increase volume" if ("badhao" in verb or "बढ़ाओ" in verb) else "decrease volume"
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase=cmd_p,
            positional_args=(step,) if step else (),
            flags=(dry.lower(),) if dry else (),
        )

    bs_m = _BRIGHTNESS_SET_RE.match(normalized_text)
    if bs_m:
        disp_t, pct, dry = bs_m.group(1), bs_m.group(2), bs_m.group(3)
        args_t = (disp_t, pct) if disp_t else (pct,)
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase="set brightness",
            positional_args=args_t,
            flags=(dry.lower(),) if dry else (),
        )

    br_m = _BRIGHTNESS_REL_HINDI_RE.match(normalized_text)
    if br_m and ("bright" in lowered or "brightness" in lowered or "ब्राइटनेस" in lowered):
        step = br_m.group(1)
        dry = br_m.group(2)
        cmd_p = "brightness down" if "kam" in lowered else "brightness up"
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase=cmd_p,
            positional_args=(step,) if step else (),
            flags=(dry.lower(),) if dry else (),
        )

    matched_phrase = ""
    remainder = ""

    # Match longest phrase at token boundary
    for phrase in matchable_phrases:
        if lowered == phrase:
            matched_phrase = phrase
            remainder = ""
            break
        if lowered.startswith(phrase + " "):
            matched_phrase = phrase
            remainder = normalized_text[len(phrase) :].strip()
            break

    # Deterministic Hinglish/Hindi window & app patterns (only when no longer exact phrase matched)
    if not matched_phrase:

        if _MOUSE_HINDI_POS_RE.match(normalized_text):
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="mouse position",
            )

        sch_m = _SCROLL_HINDI_RE.match(normalized_text)
        if sch_m:
            tgt = sch_m.group(1).strip() if sch_m.group(1) else None
            raw_dir = sch_m.group(2).lower()
            dir_map = {"upar": "up", "neeche": "down", "left": "left", "right": "right"}
            steps = sch_m.group(3).strip() if sch_m.group(3) else "3"
            dry = sch_m.group(4)
            args_l = [dir_map[raw_dir], steps]
            if tgt:
                args_l.extend(["in", tgt])
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="scroll",
                positional_args=tuple(args_l),
                flags=(dry.lower(),) if dry else (),
            )

        mon_m = _MOVE_TO_MON_RE.match(normalized_text)
        if mon_m:
            dry = mon_m.group(4)
            flags_t = (dry.lower(),) if dry else ()
            if mon_m.group(3):
                target = mon_m.group(3).strip()
                mon_sel = "2"
            else:
                target = mon_m.group(1).strip()
                mon_sel = (mon_m.group(2) or "primary").strip()
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="move to monitor",
                positional_args=tuple(tokenize_windows_safe(target)) + (mon_sel,),
                flags=flags_t,
            )

        mv_m = _MOVE_XY_RE.match(normalized_text)
        if mv_m:
            dry = mv_m.group(4)
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="move window",
                positional_args=tuple(tokenize_windows_safe(mv_m.group(1)))
                + (mv_m.group(2), mv_m.group(3)),
                flags=(dry.lower(),) if dry else (),
            )

        rs_m = _RESIZE_WH_RE.match(normalized_text)
        if rs_m:
            dry = rs_m.group(4)
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="resize",
                positional_args=tuple(tokenize_windows_safe(rs_m.group(1)))
                + (rs_m.group(2), rs_m.group(3)),
                flags=(dry.lower(),) if dry else (),
            )

        ctr_m = _CENTER_RE.match(normalized_text)
        if ctr_m:
            dry = ctr_m.group(2)
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="snap",
                positional_args=tuple(tokenize_windows_safe(ctr_m.group(1))) + ("center",),
                flags=(dry.lower(),) if dry else (),
            )

        pl_m = _PLACE_HINDI_RE.match(normalized_text)
        if pl_m:
            dry = pl_m.group(3)
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="snap",
                positional_args=tuple(tokenize_windows_safe(pl_m.group(1))) + (pl_m.group(2).lower(),),
                flags=(dry.lower(),) if dry else (),
            )

        win_m = _WIN_SUFFIX_ACTION_RE.match(normalized_text)
        if win_m:
            target = win_m.group(1).strip()
            dry = win_m.group(7)
            flags_t = (dry.lower(),) if dry else ()
            if win_m.group(2):
                cmd_phrase = "focus"
            elif win_m.group(3):
                cmd_phrase = "minimize"
            elif win_m.group(4):
                cmd_phrase = "maximize"
            elif win_m.group(5):
                cmd_phrase = "restore"
            elif win_m.group(6):
                cmd_phrase = "close"
            else:
                cmd_phrase = "windows"
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase=cmd_phrase,
                positional_args=tuple(tokenize_windows_safe(target)),
                flags=flags_t,
            )

        suffix_m = _SUFFIX_OPEN_RE.match(normalized_text)
        if suffix_m:
            target = suffix_m.group(1).strip()
            dry_flag = suffix_m.group(2)
            flags_tuple = (dry_flag.lower(),) if dry_flag else ()
            if _looks_like_web_target(target):
                return ParsedCommand(
                    raw_text=raw_text,
                    normalized_text=normalized_text,
                    matched_phrase="open url",
                    positional_args=(target,),
                    flags=flags_tuple,
                )
            return ParsedCommand(
                raw_text=raw_text,
                normalized_text=normalized_text,
                matched_phrase="open",
                positional_args=tuple(tokenize_windows_safe(target)),
                flags=flags_tuple,
            )

        status_m = _STATUS_QUERY_RE.match(normalized_text)
        if status_m:
            target = next((g for g in status_m.groups() if g), "").strip()
            if target and target.lower() not in {"system", "jarvis"}:
                return ParsedCommand(
                    raw_text=raw_text,
                    normalized_text=normalized_text,
                    matched_phrase="app status",
                    positional_args=tuple(tokenize_windows_safe(target)),
                )

    flags: list[str] = []
    positional: list[str] = []

    if remainder:
        for tok in tokenize_windows_safe(remainder):
            if tok.startswith("--") and len(tok) > 2:
                flags.append(tok.lower())
            else:
                positional.append(tok)

    # Disambiguate 'open <target>' between Part 2.1 desktop apps and Part 3.1 browser URLs/mode
    if matched_phrase == "open" and positional:
        pos_lower = [p.lower() for p in positional]
        if len(pos_lower) >= 3 and pos_lower[-3:] in (
            ["in", "automation", "mode"],
            ["in", "managed", "mode"],
        ):
            matched_phrase = "launch automation browser"
            positional = positional[:-3]
        elif (
            _looks_like_web_target(positional[0])
            or "--default" in flags
            or "--mode" in flags
            or pos_lower[-1] == "normally"
            or (len(pos_lower) >= 3 and pos_lower[-3:] in (["in", "default", "browser"], ["in", "normal", "browser"]))
        ):
            matched_phrase = "open url"

    return ParsedCommand(
        raw_text=raw_text,
        normalized_text=normalized_text,
        matched_phrase=matched_phrase,
        positional_args=tuple(positional),
        flags=tuple(flags),
    )
