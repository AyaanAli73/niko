"""Single trusted VoiceCommandSession holding bounded verified context targets across PTT turns."""

from __future__ import annotations

import collections
import re
import time
from dataclasses import dataclass, field
from typing import Any

from jarvis_lite.voice.interaction.errors import VoiceInteractionError
from jarvis_lite.voice.normalization.models import NormalizedTranscript

_CONTEXT_MINIMIZE_RE = re.compile(
    r"^(?:isko|usko|ise|use|this|that|it)\s+(?:minimize\s+karo|minimize\s+kar\s+do|chhota\s+karo|मिनिमाइज़\s+करो)$"
    r"|^minimize\s+(?:it|this|that)$",
    re.IGNORECASE,
)
_CONTEXT_MAXIMIZE_RE = re.compile(
    r"^(?:isko|usko|ise|use|this|that|it)\s+(?:maximize\s+karo|bada\s+kar\s+do|मैक्सिमाइज़\s+करो)$"
    r"|^maximize\s+(?:it|this|that)$",
    re.IGNORECASE,
)
_CONTEXT_CLOSE_RE = re.compile(
    r"^(?:isko|usko|ise|use|this|that|it)\s+(?:band\s+karo|close\s+karo|बंद\s+करो)$"
    r"|^close\s+(?:it|this|that)$",
    re.IGNORECASE,
)
_CONTEXT_PAUSE_RE = re.compile(
    r"^(?:isko|usko|ise|use|this|that|it)\s+(?:pause\s+karo|roko|रोको)$"
    r"|^pause\s+(?:it|this|that|video)$",
    re.IGNORECASE,
)
_CONTEXT_RESUME_RE = re.compile(
    r"^(?:isko|usko|ise|use|this|that|it)\s+(?:resume\s+karo|chalao|aage\s+chalao|चलाओ)$"
    r"|^resume\s+(?:it|this|that|video)$",
    re.IGNORECASE,
)
_ORDINAL_PLAY_RE = re.compile(
    r"^(?:(?:first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|pehla|pehli|पहला|पहली|dusra|dusri|दूसरा|दूसरी|teesra|teesri|तीसरा|तीसरी)\s+(?:wali|wala|one|video|result)?\s*(?:chalao|play\s+karo|open\s+karo|kholo|चलाओ|खोलो)"
    r"|(?:open|play|select)\s+(?:the\s+)?(?:first|1st|second|2nd|third|3rd)\s+one)$",
    re.IGNORECASE,
)
_AMBIGUOUS_KAM_KARO_RE = re.compile(
    r"^(?:kam\s+karo|kam\s+kar\s+do|volume\s+kam\s+karo|awaaz\s+kam\s+karo|कम\s*करो|बंद\s*करो|band\s+karo|chalo\s+band\s+karo)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VoiceContextTarget:
    target_type: str  # window | youtube_search | file_search | media_player | document
    target_id: str
    display_label: str
    session_id: str
    request_generation: int
    verified: bool
    created_monotonic: float
    expires_monotonic: float
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_expired(self, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        return t > self.expires_monotonic


@dataclass(frozen=True)
class ContextualResolutionOutcome:
    matched: bool
    resolved: bool = False
    tool_id: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    target_identity: str = ""
    clarification_category: str | None = None
    clarification_question: str | None = None
    clarification_candidates: tuple[str, ...] = ()
    error_code: str | None = None


class VoiceCommandSession:
    """Session-local verified target memory across sequential Push-to-Talk interactions."""

    def __init__(
        self,
        *,
        session_id: str,
        max_turns: int = 20,
        default_ttl_seconds: float = 180.0,
    ) -> None:
        self._session_id = session_id
        self._max_turns = max(4, min(50, int(max_turns)))
        self._ttl = max(15.0, float(default_ttl_seconds))
        self._request_generation = 1
        self._turn_summaries: collections.deque[dict[str, Any]] = collections.deque(maxlen=self._max_turns)
        self._targets: dict[str, VoiceContextTarget] = {}
        self._stale_flags: set[str] = set()

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def request_generation(self) -> int:
        return self._request_generation

    def bump_generation(self) -> int:
        self._request_generation += 1
        return self._request_generation

    def mark_stale(self, target_type: str | None = None) -> None:
        if target_type:
            self._targets.pop(target_type, None)
            self._stale_flags.add(target_type)
        else:
            self._targets.clear()
            self._stale_flags.update({"window", "youtube_search", "file_search", "media_player", "document"})

    def record_turn_meta(self, *, transcript_id: str, revision: int, status: str, tool_id: str | None) -> None:
        self._turn_summaries.append(
            {
                "transcript_id": transcript_id,
                "revision": revision,
                "status": status,
                "tool_id": tool_id,
                "generation": self._request_generation,
            }
        )

    def record_verified_outcome(
        self,
        *,
        target_type: str,
        target_id: str,
        display_label: str,
        session_id: str,
        verified: bool,
        ttl_seconds: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Store ONLY positively verified tool results bound strictly to the current trusted session."""
        if session_id != self._session_id:
            raise VoiceInteractionError(
                "VOICE_CONTEXT_STALE",
                "Rejected cross-session context update attempt.",
            )
        if not verified or not target_id.strip():
            # Unverified action results NEVER become valid future context!
            return
        now = time.monotonic()
        ttl = self._ttl if ttl_seconds is None else max(5.0, float(ttl_seconds))
        self._stale_flags.discard(target_type)
        self._targets[target_type] = VoiceContextTarget(
            target_type=target_type,
            target_id=target_id.strip(),
            display_label=display_label.strip() or target_id.strip(),
            session_id=session_id,
            request_generation=self._request_generation,
            verified=True,
            created_monotonic=now,
            expires_monotonic=now + ttl,
            metadata=dict(metadata or {}),
        )

    def get_active_target(
        self,
        target_type: str,
        *,
        session_id: str | None = None,
    ) -> tuple[VoiceContextTarget | None, bool]:
        """Return (target, was_stale_or_expired)."""
        if session_id is not None and session_id != self._session_id:
            return None, True
        entry = self._targets.get(target_type)
        if entry is None:
            return None, (target_type in self._stale_flags)
        if entry.session_id != self._session_id or not entry.verified or entry.is_expired():
            self._targets.pop(target_type, None)
            self._stale_flags.add(target_type)
            return None, True
        return entry, False

    def resolve_contextual_reference(
        self,
        norm: NormalizedTranscript,
        *,
        session_id: str,
    ) -> ContextualResolutionOutcome:
        """Resolve contextual pronouns and ordinals against verified non-stale session targets."""
        if session_id != self._session_id:
            return ContextualResolutionOutcome(
                matched=True,
                resolved=False,
                clarification_category="STALE_CONTEXT",
                clarification_question="Sir, yeh context doosre session ka hai; kripya target phir se bataiye.",
                error_code="VOICE_CONTEXT_STALE",
            )

        text = norm.canonical_command_text.strip()
        if not text:
            return ContextualResolutionOutcome(matched=False)

        # 1. Contextual window operations ("Isko minimize karo" / "Isko maximize karo" / "Isko band karo")
        for pat, tool_id in (
            (_CONTEXT_MINIMIZE_RE, "windows.minimize"),
            (_CONTEXT_MAXIMIZE_RE, "windows.maximize"),
            (_CONTEXT_CLOSE_RE, "windows.close"),
        ):
            if pat.match(text):
                win_target, stale = self.get_active_target("window", session_id=session_id)
                if win_target is None:
                    q = (
                        "Sir, pichhla window reference ab stale ya expire ho chuka hai. Kaunsi window select karni hai?"
                        if stale
                        else "Sir, koi verified active window selected nahi hai. Kaunsi window par action karna hai?"
                    )
                    return ContextualResolutionOutcome(
                        matched=True,
                        resolved=False,
                        clarification_category="STALE_CONTEXT" if stale else "MISSING_TARGET",
                        clarification_question=q,
                        error_code="VOICE_CONTEXT_STALE" if stale else "TRANSCRIPT_ALIAS_AMBIGUOUS",
                    )
                return ContextualResolutionOutcome(
                    matched=True,
                    resolved=True,
                    tool_id=tool_id,
                    arguments={"window_id": win_target.target_id},
                    target_identity=f"window:{win_target.display_label}({win_target.target_id})",
                )

        # 2. Contextual media playback ("Isko pause karo" / "Isko resume karo")
        for pat, tool_id in (
            (_CONTEXT_PAUSE_RE, "browser.media_pause"),
            (_CONTEXT_RESUME_RE, "browser.media_resume"),
        ):
            if pat.match(text):
                media_target, stale = self.get_active_target("media_player", session_id=session_id)
                if media_target is None:
                    q = (
                        "Sir, purani media selection ab available nahi hai."
                        if stale
                        else "Sir, koi verified active media player session mein nahi mila."
                    )
                    return ContextualResolutionOutcome(
                        matched=True,
                        resolved=False,
                        clarification_category="STALE_CONTEXT" if stale else "MISSING_TARGET",
                        clarification_question=q,
                        error_code="VOICE_CONTEXT_STALE" if stale else "TRANSCRIPT_INTENT_AMBIGUOUS",
                    )
                args: dict[str, Any] = {}
                if media_target.target_id != "default_media":
                    args["page_id"] = media_target.target_id
                return ContextualResolutionOutcome(
                    matched=True,
                    resolved=True,
                    tool_id=tool_id,
                    arguments=args,
                    target_identity=f"media:{media_target.display_label}",
                )

        # 3. Domain-unspecified or file ordinals ("Pehli wali chalao" / "Dusri file kholo")
        if _ORDINAL_PLAY_RE.match(text) or (
            norm.extracted_slots.get("ordinal") is not None
            and (
                norm.extracted_slots.get("ordinal_domain_ambiguous")
                or norm.extracted_slots.get("ordinal_domain") == "file_document"
            )
        ):
            idx = int(norm.extracted_slots.get("ordinal") or 1)
            dom = norm.extracted_slots.get("ordinal_domain")
            yt_target, yt_stale = self.get_active_target("youtube_search", session_id=session_id)
            file_target, file_stale = self.get_active_target("file_search", session_id=session_id)

            if dom == "file_document":
                if file_target is not None:
                    return ContextualResolutionOutcome(
                        matched=True,
                        resolved=True,
                        tool_id="documents.open",
                        arguments={"index": idx, "snapshot_id": file_target.target_id},
                        target_identity=f"file_result#{idx}:{file_target.target_id}",
                    )
                return ContextualResolutionOutcome(
                    matched=True,
                    resolved=False,
                    clarification_category="STALE_CONTEXT" if file_stale else "MISSING_TARGET",
                    clarification_question="Sir, kaunsi file kholni hai? Pehle kisi folder mein search karein.",
                    error_code="VOICE_CONTEXT_STALE" if file_stale else "CLARIFICATION_REQUIRED",
                )

            if yt_target is not None and file_target is not None:
                return ContextualResolutionOutcome(
                    matched=True,
                    resolved=False,
                    clarification_category="INTENT_AMBIGUITY",
                    clarification_question=(
                        f"Sir, YouTube result #{idx} chalana hai ya searched file #{idx} kholni hai?"
                    ),
                    clarification_candidates=("youtube_search", "file_search"),
                    error_code="TRANSCRIPT_INTENT_AMBIGUOUS",
                )
            if yt_target is not None:
                args_yt: dict[str, Any] = {"index": idx}
                if yt_target.metadata.get("page_id"):
                    args_yt["page_id"] = yt_target.metadata["page_id"]
                return ContextualResolutionOutcome(
                    matched=True,
                    resolved=True,
                    tool_id="browser.open_video_result",
                    arguments=args_yt,
                    target_identity=f"youtube_result#{idx}:{yt_target.target_id}",
                )
            if file_target is not None:
                return ContextualResolutionOutcome(
                    matched=True,
                    resolved=True,
                    tool_id="documents.open",
                    arguments={"index": idx, "snapshot_id": file_target.target_id},
                    target_identity=f"file_result#{idx}:{file_target.target_id}",
                )
            if yt_stale or file_stale:
                return ContextualResolutionOutcome(
                    matched=True,
                    resolved=False,
                    clarification_category="STALE_CONTEXT",
                    clarification_question="Sir, purani video ya search selection ab available nahi hai.",
                    error_code="VOICE_CONTEXT_STALE",
                )
            return ContextualResolutionOutcome(
                matched=True,
                resolved=False,
                clarification_category="MISSING_TARGET",
                clarification_question="Sir, aap kaunsi video ya file open/play karwana chahte hain?",
                error_code="TRANSCRIPT_INTENT_AMBIGUOUS",
            )

        # 4. Ambiguous generic "band karo" / "kam karo" when multiple domains are plausible
        if _AMBIGUOUS_KAM_KARO_RE.match(text):
            low = text.lower()
            if "kam" in low or "कम" in low:
                media_target, _ = self.get_active_target("media_player", session_id=session_id)
                if media_target is not None:
                    return ContextualResolutionOutcome(
                        matched=True,
                        resolved=False,
                        clarification_category="INTENT_AMBIGUITY",
                        clarification_question="Sir, system volume kam karna hai ya YouTube video ka volume?",
                        clarification_candidates=("audio.decrease_volume", "browser.media_set_volume"),
                        error_code="TRANSCRIPT_INTENT_AMBIGUOUS",
                    )
            else:
                return ContextualResolutionOutcome(
                    matched=True,
                    resolved=False,
                    clarification_category="INTENT_AMBIGUITY",
                    clarification_question="Sir, kya window band karni hai, playback pause karna hai, ya active operation rokna hai?",
                    clarification_candidates=("windows.close", "browser.media_pause", "automation.stop"),
                    error_code="TRANSCRIPT_INTENT_AMBIGUOUS",
                )

        return ContextualResolutionOutcome(matched=False)

    def snapshot_summary(self) -> dict[str, Any]:
        now = time.monotonic()
        active = {
            k: {
                "target_id": v.target_id,
                "display_label": v.display_label,
                "expires_in_s": round(max(0.0, v.expires_monotonic - now), 1),
            }
            for k, v in self._targets.items()
            if not v.is_expired(now)
        }
        return {
            "session_id": self._session_id,
            "request_generation": self._request_generation,
            "turn_count": len(self._turn_summaries),
            "active_targets": active,
            "stale_target_types": sorted(self._stale_flags),
        }
