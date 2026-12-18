"""Deterministic argument grounding and literal preservation verification."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.aliases import AliasResolver
from jarvis_lite.brain.literal_parser import MalformedQuoteError, extract_quoted_spans
from jarvis_lite.brain.number_parser import NumericArgumentParser
from jarvis_lite.brain.planning.action_schema import AIProposal, AIProposalKind
from jarvis_lite.brain.planning.errors import AI_ARGUMENT_NOT_GROUNDED
from jarvis_lite.brain.planning.tool_catalog import REVIEWED_AI_WORKFLOW_IDS
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.contracts import ToolDefinition

_AMBIGUOUS_GENERIC_TERMS = frozenset({"thing", "that", "it", "cheez", "woh", "iska", "something", "this"})
_COMMAND_STOPWORDS = frozenset(
    {
        "youtube", "google", "yt", "search", "find", "for", "on", "in", "par", "pe", "me", "mein",
        "karo", "kar", "do", "dhundo", "khojo", "look", "up", "please", "jarvis", "the", "a",
        "यूट्यूब", "गूगल", "पर", "में", "खोजो", "ढूंढो", "करो",
    }
)


def _extract_user_numbers(user_text: str, parser: NumericArgumentParser) -> set[int]:
    nums: set[int] = set()
    norm = parser.normalize_digits(user_text.lower())
    for m in re.findall(r"(?<![a-z0-9])\d+(?:\.\d+)?(?![a-z0-9])", norm):
        try:
            f = float(m)
            if f.is_integer():
                nums.add(int(f))
        except ValueError:
            pass
    # Also scan reviewed number words
    words = re.findall(r"[\w\u0900-\u097f]+", norm)
    for w in words:
        pn = parser.parse_number(w, integer_only=True)
        if pn.valid and isinstance(pn.value, int):
            nums.add(pn.value)
    return nums


def evaluate_argument_grounding(
    user_text: str,
    proposal: AIProposal,
    *,
    tool_definition: ToolDefinition,
    config: JarvisConfig | None,
    alias_resolver: AliasResolver,
) -> tuple[bool, dict[str, Any], str | None, str]:
    """Verify arguments against literal user spans, explicit numbers, and trusted aliases/defaults."""
    if proposal.kind != AIProposalKind.ACTION:
        return True, {}, None, "Non-action proposal requires no argument grounding."

    args = dict(proposal.arguments)
    tid = tool_definition.tool_id
    num_parser = NumericArgumentParser()

    try:
        spans = extract_quoted_spans(user_text)
    except MalformedQuoteError as exc:
        return False, {}, AI_ARGUMENT_NOT_GROUNDED, f"Malformed quoted literal in request: {exc}"

    # 1. Preserve quoted literals verbatim across query/target/url/name arguments
    if spans:
        expected_literals = {sp.literal_value for sp in spans}
        for key in ("query", "target", "url", "name"):
            if key in args and isinstance(args[key], str):
                if args[key] not in expected_literals:
                    return (
                        False,
                        {},
                        AI_ARGUMENT_NOT_GROUNDED,
                        f"Literal preservation violation: '{key}' changed user quoted payload.",
                    )

    # 2. Search query faithfulness (unquoted queries must come from user tokens, never fabricated)
    if tid in {"browser.search_google", "browser.search_youtube", "browser.search"}:
        q = str(args.get("query", "")).strip()
        if not q:
            return False, {}, AI_ARGUMENT_NOT_GROUNDED, "Search query missing."
        if not spans:
            q_tokens = [t for t in re.findall(r"[\w\u0900-\u097f+\-#]+", q.lower()) if t not in _COMMAND_STOPWORDS]
            u_tokens = set(re.findall(r"[\w\u0900-\u097f+\-#]+", user_text.lower()))
            if not q_tokens or any(qt not in u_tokens for qt in q_tokens):
                return (
                    False,
                    {},
                    AI_ARGUMENT_NOT_GROUNDED,
                    f"Proposed search query '{q}' contains terms not grounded in user text.",
                )

    # 3. URL / browser.open_url grounding
    if tid == "browser.open_url":
        target = str(args.get("target", "")).strip()
        if not target or (target.lower() not in user_text.lower() and not any(target == s.literal_value for s in spans)):
            return (
                False,
                {},
                AI_ARGUMENT_NOT_GROUNDED,
                f"Browser target '{target}' must be explicitly named in user request.",
            )

    # 4. Numeric grounding (audio.set_volume / increase_volume / decrease_volume / tab index)
    user_nums = _extract_user_numbers(user_text, num_parser)
    if tid == "audio.set_volume":
        pct = args.get("percent")
        if not user_nums:
            return (
                False,
                {},
                AI_ARGUMENT_NOT_GROUNDED,
                "Cannot guess a volume percentage when the user did not specify a number.",
            )
        if pct not in user_nums:
            return (
                False,
                {},
                AI_ARGUMENT_NOT_GROUNDED,
                f"Proposed volume {pct}% does not match user-specified value {sorted(user_nums)}.",
            )
    for num_key in ("step", "index"):
        if num_key in args and isinstance(args[num_key], int):
            if args[num_key] not in user_nums:
                return (
                    False,
                    {},
                    AI_ARGUMENT_NOT_GROUNDED,
                    f"Proposed {num_key}={args[num_key]} is not grounded in user input numbers.",
                )

    # 5. Approved application / window target resolution (never invent aliases or open "that thing")
    lower_tokens = set(re.findall(r"[\w\u0900-\u097f]+", user_text.lower()))
    if "alias" in args and tid in {"apps.open", "apps.status", "apps.info"}:
        alias = str(args["alias"]).strip().lower()
        alias_res = alias_resolver.resolve_application(alias)
        if not alias_res.resolved or not alias_res.canonical_id or alias_res.ambiguous:
            return (
                False,
                {},
                AI_ARGUMENT_NOT_GROUNDED,
                f"Unknown, ambiguous, or unapproved application alias '{alias}'.",
            )
        resolved = alias_res.canonical_id
        # Ensure request isn't purely vague ("open that thing") without app/editor/browser cue
        has_generic_cue = any(
            k in user_text.lower()
            for k in (
                resolved,
                resolved.replace("_", " "),
                "chrome",
                "edge",
                "browser",
                "internet",
                "ब्राउज़र",
                "ब्राउजर",
                "editor",
                "code editor",
                "ide",
                "coding",
                "notepad",
                "calculator",
                "paint",
                "spotify",
                "vlc",
                "explorer",
            )
        )
        if not has_generic_cue or (lower_tokens & _AMBIGUOUS_GENERIC_TERMS and resolved not in user_text.lower()):
            return (
                False,
                {},
                AI_ARGUMENT_NOT_GROUNDED,
                f"Application target '{resolved}' is not clearly grounded in user input.",
            )
        # Ensure explicitly named app token in user_text does not conflict with proposed alias
        explicit_app_cues = (
            "notepad",
            "calculator",
            "chrome",
            "edge",
            "vscode",
            "vlc",
            "spotify",
            "paint",
            "explorer",
            "terminal",
        )
        for cue in explicit_app_cues:
            if cue in lower_tokens:
                cue_res = alias_resolver.resolve_application(cue)
                if cue_res.resolved and cue_res.canonical_id and cue_res.canonical_id != resolved:
                    return (
                        False,
                        {},
                        AI_ARGUMENT_NOT_GROUNDED,
                        f"User named '{cue}' ({cue_res.canonical_id}), conflicting with proposed alias '{resolved}'.",
                    )

        # Reject mismatched domain guesses (e.g. user said "internet/browser", model picked "notepad")
        if any(k in lower_tokens for k in ("browser", "internet", "ब्राउज़र", "ब्राउजर")):
            pref_browser = config.applications.preferred_browser if config else "google_chrome"
            if resolved != pref_browser and resolved not in {"google_chrome", "microsoft_edge", "mozilla_firefox"}:
                return (
                    False,
                    {},
                    AI_ARGUMENT_NOT_GROUNDED,
                    f"Browser request cannot be satisfied by unrelated app '{resolved}'.",
                )
        if any(k in lower_tokens for k in ("editor", "ide")) and "code" not in lower_tokens and resolved == "vscode":
            return (
                False,
                {},
                AI_ARGUMENT_NOT_GROUNDED,
                "Ambiguous editor request ('editor' without specifying VS Code or Notepad); clarification required.",
            )
        if any(k in lower_tokens for k in ("editor", "ide")) and "code" not in lower_tokens and resolved not in {"vscode", "notepad"}:
            return False, {}, AI_ARGUMENT_NOT_GROUNDED, f"Editor alias '{resolved}' is not supported."
        args["alias"] = resolved

    if "window_id" in args and tid.startswith("windows."):
        wid = str(args["window_id"]).strip().lower()
        w_res = alias_resolver.resolve_application(wid)
        resolved_w = w_res.canonical_id if (w_res.resolved and w_res.canonical_id) else wid
        if resolved_w not in user_text.lower() and wid not in user_text.lower():
            return (
                False,
                {},
                AI_ARGUMENT_NOT_GROUNDED,
                f"Window target '{args['window_id']}' is not grounded in the user request.",
            )

    # 6. Scoped workflow grounding (only reviewed named workflows + grounded parameters)
    if tid == "workflows.run":
        wf_id = str(args.get("workflow_id", "")).strip()
        if wf_id not in REVIEWED_AI_WORKFLOW_IDS:
            return (
                False,
                {},
                AI_ARGUMENT_NOT_GROUNDED,
                f"Workflow '{wf_id}' is not in the approved AI-accessible workflow list.",
            )
        params = args.get("parameters") or {}
        if not isinstance(params, dict):
            return False, {}, AI_ARGUMENT_NOT_GROUNDED, "Workflow parameters must be an object."
        for pk, pv in params.items():
            if pk == "project_name" and isinstance(pv, str):
                if pv.lower() not in user_text.lower():
                    return (
                        False,
                        {},
                        AI_ARGUMENT_NOT_GROUNDED,
                        f"Project name '{pv}' was not supplied by the user.",
                    )

    return True, args, None, "Arguments grounded."
