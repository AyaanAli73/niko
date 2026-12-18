"""Ambiguous-target and demonstrative pronoun detection without guessing."""

from __future__ import annotations

import re
from dataclasses import dataclass

from jarvis_lite.brain.clarification import build_clarification
from jarvis_lite.brain.models import ClarificationRequest

_AMBIGUOUS_OPEN_RE = re.compile(
    r"^(?:(?:open|launch|start|close|focus|minimize|maximize|restore)\s+(?:that(?:\s+(?:thing|file|folder|document|app))?|this(?:\s+(?:thing|file|folder|document|app))?|it|something|anything|the\s+app|the\s+file|the\s+folder|the\s+document|the\s+(?:first|1st|second|2nd|third|3rd|other)\s+one)"
    r"|(?:woh|wo|woh\s+cheez|wo\s+cheez|ye\s+cheez|usko|isko|kuch|kuchh|app|file|folder|document|इसे|उसे|उसको|इसको|वह\s+चीज़|यह\s+चीज़|दूसरा\s+वाला|दूसरी\s+वाली|पहला\s+वाला)\s+(?:open(?:\s+karo|\s+kar\s+do)?|close(?:\s+karo)?|band\s+karo|band\s+kar\s+do|kholo|khol\s+do|khol|chalao|focus(?:\s+karo)?|खोलो|खोल\s+दो|खोल\s+कर\s+दिखाओ|बंद\s+करो|बंद\s+कर\s+दीजिए|चलाओ)"
    r"|(?:open|kholo|खोलो)\s+(?:app|file|folder|document|something|वह|यह|उसे|उसको|इसे|कोई\s+फाइल)"
    r"|(?:dusri|dusra|doosri|doosra)\s+wali\s+(?:chalao|kholo))$",
    re.IGNORECASE,
)

_AMBIGUOUS_AUDIO_RE = re.compile(
    r"^(?:(?:set|adjust)\s+(?:the\s+)?(?:volume|sound)|volume\s+(?:set\s+karo|kar\s+do)|awaaz\s+(?:set\s+karo|kar\s+do))$",
    re.IGNORECASE,
)

_AMBIGUOUS_RENAME_RE = re.compile(
    r"^(?:rename\s+(?:that|this|the\s+file|a\s+file|file)|file\s+rename\s+karo|naam\s+badlo)$",
    re.IGNORECASE,
)

_AMBIGUOUS_WRITE_RE = re.compile(
    r"^(?:write\s+something(?:\s+in\s+.+)?|edit\s+(?:that|this|the\s+file|a\s+file))$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AmbiguityMatch:
    ambiguous: bool
    intent_id: str | None = None
    clarification: ClarificationRequest | None = None
    error_code: str = "CLARIFICATION_REQUIRED"


def detect_ambiguous_request(
    masked_text: str,
    *,
    request_id: str,
    session_id: str = "",
    permitted_app_candidates: tuple[str, ...] = (),
    permitted_root_candidates: tuple[str, ...] = (),
) -> AmbiguityMatch:
    text = " ".join(masked_text.strip().split())
    low = text.lower().rstrip(".।?! ")

    if _AMBIGUOUS_OPEN_RE.match(low):
        if "file" in low or "फाइल" in low or "document" in low:
            return AmbiguityMatch(
                ambiguous=True,
                intent_id="document.open",
                clarification=build_clarification(
                    originating_request_id=request_id,
                    missing_slots=("target",),
                    question="Sir, aap kaunsi file ya document open karna chahte hain?",
                    permitted_candidates=permitted_root_candidates,
                    session_id=session_id,
                ),
            )
        if "dusri wali" in low or "doosri wali" in low or "chalao" in low:
            return AmbiguityMatch(
                ambiguous=True,
                intent_id="browser.media.play_result",
                clarification=build_clarification(
                    originating_request_id=request_id,
                    missing_slots=("target",),
                    question="Sir, aap kaunsi video ya track chalana chahte hain?",
                    session_id=session_id,
                ),
            )
        return AmbiguityMatch(
            ambiguous=True,
            intent_id="application.open",
            clarification=build_clarification(
                originating_request_id=request_id,
                missing_slots=("target",),
                question="Sir, kaunsa application ya document kholna hai?",
                permitted_candidates=permitted_app_candidates,
                session_id=session_id,
            ),
        )

    if _AMBIGUOUS_AUDIO_RE.match(low):
        return AmbiguityMatch(
            ambiguous=True,
            intent_id="audio.volume.set",
            clarification=build_clarification(
                originating_request_id=request_id,
                missing_slots=("percent",),
                question="Sir, volume kitna percent set karna hai (0 se 100 ke beech)?",
                session_id=session_id,
            ),
        )

    if _AMBIGUOUS_RENAME_RE.match(low):
        return AmbiguityMatch(
            ambiguous=True,
            intent_id="filesystem.rename",
            clarification=build_clarification(
                originating_request_id=request_id,
                missing_slots=("source", "new_name"),
                question="Sir, kis file ka naam badalna hai aur naya naam kya rakhna hai?",
                permitted_candidates=permitted_root_candidates,
                session_id=session_id,
            ),
        )

    if _AMBIGUOUS_WRITE_RE.match(low):
        return AmbiguityMatch(
            ambiguous=True,
            intent_id="filesystem.text.append",
            clarification=build_clarification(
                originating_request_id=request_id,
                missing_slots=("target", "text"),
                question="Sir, kis file mein kya exact text likhna ya append karna hai?",
                session_id=session_id,
            ),
        )

    return AmbiguityMatch(ambiguous=False)
