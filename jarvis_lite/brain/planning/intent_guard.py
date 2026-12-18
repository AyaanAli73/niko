"""Deterministic IntentGuard preventing informational, negated, or unrelated tool proposals."""

from __future__ import annotations

import re

from jarvis_lite.brain.aliases import AliasResolver
from jarvis_lite.brain.literal_parser import MalformedQuoteError, mask_quoted_segments
from jarvis_lite.brain.negation import classify_unquoted_safety
from jarvis_lite.brain.planning.action_schema import AIProposal, AIProposalKind
from jarvis_lite.brain.planning.errors import AI_INTENT_MISMATCH
from jarvis_lite.tools.contracts import ToolDefinition, ToolRiskLevel

_INFO_OR_HOWTO_RE = re.compile(
    r"^(?:"
    r"(?:what|why|who|when|where|which)\s+(?:is|are|was|were|does|do|did|can|could)\b"
    r"|how\s+(?:do|can|should|would|to)\b"
    r"|explain(?:\s+how\s+to)?\b"
    r"|define\b|describe\b|tell\s+me\s+(?:about|how\s+to)\b"
    r"|write\s+(?:an?\s+|some\s+)?(?:essay|poem|story|article|explanation)\b"
    r"|would\s+it\b|should\s+i\b|if\s+i\b"
    r")",
    re.IGNORECASE,
)

_HI_INFO_RE = re.compile(
    r"(?:"
    r"\bkya\s+hai\b|\bkyon\s+hai\b|\bkaise\s+(?:kaam\s+karta|karte|kholte|band\s+karte|badhate)\s+hai\b"
    r"|\bke\s+baare\s+mein\s+batao\b|\bsamjhao\b"
    r"|क्या\s+है|कैसे\s+काम\s+करता|कैसे\s+करते|समझाओ"
    r")",
    re.IGNORECASE,
)

_QUOTED_ONLY_ACTION_VERB_RE = re.compile(
    r"^(?:he|she|someone|the\s+pdf|the\s+file|the\s+document|it|someone\s+else)\s+(?:said|wrote|told|contains)\b",
    re.IGNORECASE,
)

_POLITE_ACTION_REQUEST_RE = re.compile(
    r"^(?:(?:could|can|would|will)\s+you(?:\s+please)?\s+|please\s+|kya\s+(?:aap|tum)\s+)"
    r"|\b(?:kar\s+sakte\s+ho(?:\s+kya)?|khol\s+sakte\s+ho(?:\s+kya)?)\b",
    re.IGNORECASE,
)

_ACTION_DOMAIN_HINTS: dict[str, tuple[str, ...]] = {
    "APPLICATION": (
        "open", "launch", "start", "app", "browser", "chrome", "edge", "notepad", "calculator",
        "vscode", "code", "editor", "paint", "spotify", "vlc", "explorer", "internet", "kholo", "khol",
        "chalao", "chalu", "खोलो", "खोलना", "चलाओ", "ब्राउज़र", "एडिटर", "is", "running", "installed", "list",
    ),
    "AUDIO": (
        "volume", "sound", "audio", "mute", "unmute", "awaaz", "awaz", "kam", "zyada", "badhao",
        "ghatao", "dhimi", "tez", "loud", "quiet", "louder", "quieter", "आवाज़", "आवाज", "कम", "बढ़ाओ",
    ),
    "BROWSER": (
        "google", "youtube", "yt", "search", "find", "browse", "url", "website", "tab", "tabs",
        "video", "play", "pause", "resume", "dhundo", "khojo", "chalana", "internet", "यूट्यूब", "गूगल", "खोजो", "ढूंढो",
    ),
    "WINDOW": (
        "window", "minimize", "maximize", "restore", "focus", "switch", "windows", "chhota", "bada", "विंडो", "सामने",
    ),
    "FILES": (
        "file", "files", "folder", "folders", "downloads", "documents", "desktop", "pdf", "find",
        "search", "latest", "recent", "roots", "dhundo", "फाइल", "फोल्डर",
    ),
    "DOCUMENTS": ("document", "doc", "file", "open", "metadata", "status", "pdf"),
    "WORKFLOWS": ("workflow", "workspace", "project", "setup", "coding", "study", "python", "web"),
}


def evaluate_intent_grounding(
    user_text: str,
    proposal: AIProposal,
    *,
    tool_definition: ToolDefinition | None = None,
    alias_resolver: AliasResolver | None = None,
) -> tuple[bool, str | None, str]:
    """Verify an ACTION proposal genuinely matches an actionable, non-negated user intent."""
    if proposal.kind != AIProposalKind.ACTION:
        return True, None, "Non-action proposal requires no intent action check."

    raw = " ".join(user_text.strip().split())
    if not raw:
        return False, AI_INTENT_MISMATCH, "Empty user request cannot authorize a desktop action."

    try:
        masked, _spans = mask_quoted_segments(raw)
    except MalformedQuoteError:
        masked = raw

    # 1. Enforce Part 5.1 unquoted safety gates (never bypass negation / conflict / compound)
    safety = classify_unquoted_safety(masked)
    if safety.is_negated or safety.is_conflicting_correction or safety.is_compound:
        return (
            False,
            AI_INTENT_MISMATCH,
            safety.reason or "Instruction is negated, conflicting, or compound and cannot run via AI action.",
        )

    # 2. Block informational / how-to / hypothetical / quoted attribution requests
    is_read_only = tool_definition is not None and tool_definition.risk_level == ToolRiskLevel.READ_ONLY
    if _INFO_OR_HOWTO_RE.search(masked) or _HI_INFO_RE.search(masked) or _QUOTED_ONLY_ACTION_VERB_RE.search(masked):
        if not (is_read_only and re.search(r"^(?:is|are|what\s+is\s+(?:the\s+)?(?:current\s+)?volume|list|show)\b", masked, re.IGNORECASE)):
            return (
                False,
                AI_INTENT_MISMATCH,
                "Informational, 'how-to', or hypothetical prompt cannot trigger a tool action.",
            )

    if masked.endswith("?") and not is_read_only and not _POLITE_ACTION_REQUEST_RE.search(masked):
        return (
            False,
            AI_INTENT_MISMATCH,
            "Interrogative request cannot automatically invoke a state-changing tool.",
        )

    # 3. Domain coherence check so e.g. audio prompt never triggers browser/apps
    if tool_definition is not None:
        cat = tool_definition.category.value
        hints = _ACTION_DOMAIN_HINTS.get(cat, ())
        tokens = set(re.findall(r"[\w\u0900-\u097f]+", masked.lower()))
        has_domain_signal = any(h in tokens or h in masked.lower() for h in hints)
        if not has_domain_signal and cat == "APPLICATION" and alias_resolver is not None:
            has_domain_signal = any(alias_resolver.resolve_application(t).resolved for t in tokens)
        if not has_domain_signal:
            return (
                False,
                AI_INTENT_MISMATCH,
                f"Proposed tool category '{cat}' lacks supporting intent cues in the user request.",
            )

        # Prevent out-of-range explicit volume requests (>100 or <0) from guessing step audio.increase/decrease
        if proposal.tool_id in {"audio.increase_volume", "audio.decrease_volume"}:
            for m in re.findall(r"(?<![a-z0-9])-?\d+(?:\.\d+)?(?![a-z0-9])", masked.lower()):
                try:
                    num = float(m)
                except ValueError:
                    continue
                if num < 0 or num > 100:
                    return (
                        False,
                        AI_INTENT_MISMATCH,
                        f"Explicit out-of-range value '{m}' cannot be satisfied by relative volume change.",
                    )

    return True, None, "Intent grounding verified."
