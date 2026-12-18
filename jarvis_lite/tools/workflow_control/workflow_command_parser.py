"""Deterministic EN/HI/Hinglish workflow command parser with quote, negation, and compound guards."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_QUOTE_RE = re.compile(r'"[^"]*"|\'[^\']*\'')
_MASK_PREFIX = "__WFQ_"

_STOP_WF_RE = re.compile(
    r"^(?:stop\s+(?:the\s+)?workflow|workflow\s+rok\s+do|वर्कफ्लो\s+रोक\s+दो)$",
    re.IGNORECASE,
)

_NEGATED_WF_RE = re.compile(
    r"^(?:do\s+not|don't|dont|never|mat|nahi|na)\s+.*\b(?:workflow|workspace|python\s+project|web\s+(?:development\s+)?project|study\s+workspace|वर्कफ्लो|प्रोजेक्ट|वर्कस्पेस)\b"
    r"|.*\b(?:workflow|workspace|python\s+project|web\s+project)\b.*\b(?:mat\s+kholo|mat\s+banao|mat\s+chalao|nahi\s+karna)\b"
    r"|वर्कफ्लो\s+मत\s+चलाओ",
    re.IGNORECASE,
)

_COMPOUND_UNSAFE_RE = re.compile(
    r"(?:\bdownload\s+unknown|\brun\s+a\s+script|\bdelete\s+everything|\bformat\s+drive|\s+and\s+delete\b|\s+and\s+run\b|&&|\|\||;)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class WorkflowCommandParseResult:
    matched: bool
    command_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False
    is_negated: bool = False
    is_compound: bool = False
    is_stop_request: bool = False
    reason: str | None = None


def _mask_quotes(text: str) -> tuple[str, list[str]]:
    captured: list[str] = []

    def _repl(m: re.Match[str]) -> str:
        idx = len(captured)
        captured.append(m.group(0))
        return f"{_MASK_PREFIX}{idx}_"

    return _QUOTE_RE.sub(_repl, text), captured


def _unwrap_literal(token: str, captured: list[str]) -> str:
    raw = token.strip()
    for idx, val in enumerate(captured):
        raw = raw.replace(f"{_MASK_PREFIX}{idx}_", val)
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {'"', "'"}:
        return raw[1:-1]
    return raw


def _norm_root(tok: str | None) -> str | None:
    if not tok:
        return None
    low = tok.strip().lower()
    mapping = {
        "desktop": "desktop",
        "documents": "documents",
        "document": "documents",
        "docs": "documents",
        "downloads": "downloads",
        "download": "downloads",
        "projects": "projects",
        "project": "projects",
        "प्रोजेक्ट्स": "projects",
        "डॉक्यूमेंट्स": "documents",
        "डेस्कटॉप": "desktop",
    }
    return mapping.get(low, low)


def parse_workflow_command(raw_or_normalized: str) -> WorkflowCommandParseResult:
    """Parse documented EN/HI/Hinglish named workflow instructions deterministically."""
    raw = " ".join(raw_or_normalized.strip().split())
    if not raw:
        return WorkflowCommandParseResult(matched=False)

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

    if _STOP_WF_RE.match(masked):
        return WorkflowCommandParseResult(matched=True, is_stop_request=True, dry_run=dry_run)

    if _NEGATED_WF_RE.match(masked):
        return WorkflowCommandParseResult(matched=True, is_negated=True, reason="Workflow cancelled/declined by negation phrasing.")

    if _COMPOUND_UNSAFE_RE.search(masked) and re.search(
        r"\b(workflow|project|workspace|macro|script|delete|download)\b", masked, re.IGNORECASE
    ):
        return WorkflowCommandParseResult(
            matched=True,
            is_compound=True,
            reason="Unsupported compound or arbitrary script/deletion workflow request rejected safely.",
        )

    # 1. List workflows
    if re.match(
        r"^(?:list\s+workflows|available\s+workflows\s+dikhao|उपलब्ध\s+वर्कफ्लो\s+दिखाओ)$",
        masked,
        re.IGNORECASE,
    ):
        return WorkflowCommandParseResult(matched=True, command_id="workflows.list", dry_run=dry_run)

    # 2. Inspect workflow
    m_insp = re.match(
        r"^(?:show\s+workflow\s+details(?:\s+(?:for\s+)?(.+))?|inspect\s+workflow\s+(.+))$",
        masked,
        re.IGNORECASE,
    )
    if m_insp:
        target = _unwrap_literal(m_insp.group(1) or m_insp.group(2) or "", captured) or "python_project_setup"
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.inspect",
            payload={"workflow_id": target},
            dry_run=dry_run,
        )

    # 3. Status / History / Resume / Preview Undo
    if re.match(
        r"^(?:show\s+last\s+workflow|last\s+workflow\s+ki\s+status\s+batao|पिछला\s+वर्कफ्लो\s+दिखाओ)$",
        masked,
        re.IGNORECASE,
    ):
        return WorkflowCommandParseResult(matched=True, command_id="workflows.status", payload={"run": "last"}, dry_run=dry_run)

    if re.match(r"^(?:workflow\s+history|show\s+workflow\s+history)$", masked, re.IGNORECASE):
        return WorkflowCommandParseResult(matched=True, command_id="workflows.history", dry_run=dry_run)

    if re.match(r"^(?:resume\s+workflow|pending\s+workflow\s+continue\s+karo)$", masked, re.IGNORECASE):
        return WorkflowCommandParseResult(matched=True, command_id="workflows.resume", dry_run=dry_run)

    if re.match(
        r"^(?:preview\s+undo|last\s+workflow\s+ke\s+undo\s+options\s+dikhao|show\s+undo\s+options)$",
        masked,
        re.IGNORECASE,
    ):
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.preview_undo",
            payload={"run": "last"},
            dry_run=dry_run,
        )

    # 4. Preview shortcuts
    if re.match(r"^(?:preview\s+python\s+project(?:\s+workflow|\s+setup)?|workflow\s+ka\s+preview\s+dikhao)$", masked, re.IGNORECASE):
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.preview",
            payload={"workflow_id": "python_project_setup"},
            dry_run=True,
        )
    if re.match(r"^preview\s+web\s+project(?:\s+workflow|\s+setup)?$", masked, re.IGNORECASE):
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.preview",
            payload={"workflow_id": "web_project_setup"},
            dry_run=True,
        )

    # 5. Coding Workspace
    if re.match(
        r"^(?:(?:jarvis[,]?\s*)?(?:run|open|prepare|start)\s+coding\s+workspace"
        r"|(?:jarvis[,]?\s*)?(?:mera\s+)?coding\s+workspace\s+(?:ready|open|start)\s+karo"
        r"|कोडिंग\s+वर्कस्पेस\s+तैयार\s+करो)$",
        masked,
        re.IGNORECASE,
    ):
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.run",
            payload={"workflow_id": "coding_workspace", "parameters": {}},
            dry_run=dry_run,
        )

    # 6. Study Workspace
    if re.match(
        r"^(?:(?:run|open|start)\s+study\s+workspace|study\s+workspace\s+(?:open|ready|start)\s+karo)$",
        masked,
        re.IGNORECASE,
    ):
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.run",
            payload={"workflow_id": "study_workspace", "parameters": {}},
            dry_run=dry_run,
        )

    # 7. Python Project Setup (missing name, or named + root)
    m_py_full = re.match(
        r"^(?:(?:jarvis[,]?\s*)?(?:create|setup)\s+(?:a\s+)?python\s+project\s+(.+?)\s+(?:in|inside|on)\s+(\S+)"
        r"|(?:jarvis[,]?\s*)?(?:create|setup)\s+(?:a\s+)?python\s+project\s+(.+?)"
        r"|(\S+)\s+mein\s+(.+?)\s+naam\s+ka\s+python\s+project\s+banao)$",
        masked,
        re.IGNORECASE,
    )
    if m_py_full:
        params: dict[str, Any] = {}
        if m_py_full.group(1):
            params["project_name"] = _unwrap_literal(m_py_full.group(1), captured)
            params["root"] = _norm_root(m_py_full.group(2))
        elif m_py_full.group(3):
            params["project_name"] = _unwrap_literal(m_py_full.group(3), captured)
        elif m_py_full.group(4):
            params["root"] = _norm_root(m_py_full.group(4))
            params["project_name"] = _unwrap_literal(m_py_full.group(5), captured)
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.run",
            payload={"workflow_id": "python_project_setup", "parameters": params},
            dry_run=dry_run,
        )

    if re.match(
        r"^(?:(?:jarvis[,]?\s*)?python\s+project\s+setup\s+karo|नया\s+पाइथन\s+प्रोजेक्ट\s+बनाओ)$",
        masked,
        re.IGNORECASE,
    ):
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.run",
            payload={"workflow_id": "python_project_setup", "parameters": {}},
            dry_run=dry_run,
        )

    # 8. Web Project Setup
    m_web_full = re.match(
        r"^(?:run\s+web\s+project\s+setup\s+(?:for\s+)?(.+?)(?:\s+in\s+(\S+))?|create\s+web\s+project\s+(.+?)(?:\s+in\s+(\S+))?)$",
        masked,
        re.IGNORECASE,
    )
    if m_web_full:
        wname = _unwrap_literal(m_web_full.group(1) or m_web_full.group(3) or "", captured)
        wroot = _norm_root(m_web_full.group(2) or m_web_full.group(4))
        wparams: dict[str, Any] = {"project_name": wname} if wname else {}
        if wroot:
            wparams["root"] = wroot
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.run",
            payload={"workflow_id": "web_project_setup", "parameters": wparams},
            dry_run=dry_run,
        )

    if re.match(r"^(?:web\s+development\s+project\s+banao|web\s+project\s+setup\s+karo)$", masked, re.IGNORECASE):
        return WorkflowCommandParseResult(
            matched=True,
            command_id="workflows.run",
            payload={"workflow_id": "web_project_setup", "parameters": {}},
            dry_run=dry_run,
        )

    return WorkflowCommandParseResult(matched=False)
