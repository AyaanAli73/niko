"""Voice execution mode precedence and session/revision/proposal-bound confirmation locks."""

from __future__ import annotations

import threading
import time
import uuid

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.interaction.errors import VoiceInteractionError
from jarvis_lite.voice.interaction.models import (
    VoiceConfirmationRecord,
    VoiceExecutionMode,
    VoiceProposal,
)

_DESTRUCTIVE_TOOL_PREFIXES = ("power.",)
_DESTRUCTIVE_TOOL_IDS = frozenset({"windows.close", "browser.tabs_close", "files.delete", "workflows.execute_undo"})
_TRUSTED_CONFIRM_CHANNELS = frozenset({"TRUSTED_UI_BUTTON", "TRUSTED_TYPED_CONFIRM"})


def resolve_voice_execution_mode(config: JarvisConfig | None) -> VoiceExecutionMode:
    """Enforce safest effective precedence: approved_low_risk stays blocked during Part 6.4."""
    if config is None:
        return VoiceExecutionMode.PREVIEW_ONLY
    if not config.voice.routing.enabled:
        return VoiceExecutionMode.PREVIEW_ONLY
    if config.voice.routing.allow_automatic_execution:
        return VoiceExecutionMode.PREVIEW_ONLY
    raw_mode = str(config.voice.routing.execution_mode).strip().lower()
    if raw_mode == "review_and_confirm":
        return VoiceExecutionMode.REVIEW_AND_CONFIRM
    return VoiceExecutionMode.PREVIEW_ONLY


def is_tool_destructive(tool_id: str | None) -> bool:
    if not tool_id:
        return False
    low = tool_id.strip().lower()
    return low.startswith(_DESTRUCTIVE_TOOL_PREFIXES) or low in _DESTRUCTIVE_TOOL_IDS


class VoiceConfirmationManager:
    """Manages single-use confirmations bound to session, transcript revision, arguments, and target."""

    def __init__(self, *, ttl_seconds: float = 60.0) -> None:
        self._ttl = max(10.0, float(ttl_seconds))
        self._lock = threading.Lock()
        self._records: dict[str, VoiceConfirmationRecord] = {}

    def issue(
        self,
        *,
        session_id: str,
        proposal: VoiceProposal,
        request_generation: int,
    ) -> VoiceConfirmationRecord:
        if not session_id:
            raise VoiceInteractionError(
                "VOICE_CONFIRMATION_REQUIRED",
                "Active trusted session_id is required to issue voice confirmation.",
            )
        if not proposal.tool_id:
            raise VoiceInteractionError(
                "VOICE_EXECUTION_BLOCKED",
                "Cannot issue confirmation for proposal without a validated tool_id.",
            )
        now = time.monotonic()
        cid = f"vconf_{uuid.uuid4().hex[:12]}"
        rec = VoiceConfirmationRecord(
            confirmation_id=cid,
            session_id=session_id,
            transcript_id=proposal.transcript_id,
            revision=proposal.revision,
            proposal_id=proposal.proposal_id,
            tool_id=proposal.tool_id,
            arguments_hash=proposal.arguments_hash,
            target_identity=proposal.target_identity,
            request_generation=request_generation,
            created_monotonic=now,
            expires_monotonic=now + self._ttl,
        )
        with self._lock:
            self._records[cid] = rec
        return rec

    def invalidate_for_transcript(self, transcript_id: str) -> int:
        count = 0
        with self._lock:
            for rec in self._records.values():
                if rec.transcript_id == transcript_id and not rec.consumed and not rec.invalidated:
                    rec.invalidated = True
                    count += 1
        return count

    def invalidate_session(self, session_id: str) -> int:
        count = 0
        with self._lock:
            for rec in self._records.values():
                if rec.session_id == session_id and not rec.consumed and not rec.invalidated:
                    rec.invalidated = True
                    count += 1
        return count

    def verify_and_consume(
        self,
        *,
        confirmation_id: str | None,
        channel: str,
        session_id: str,
        proposal: VoiceProposal,
        request_generation: int,
    ) -> VoiceConfirmationRecord:
        """Strictly validate channel, binding, expiry, and single-use semantics."""
        if channel not in _TRUSTED_CONFIRM_CHANNELS:
            raise VoiceInteractionError(
                "VOICE_CONFIRMATION_UNTRUSTED",
                (
                    f"Untrusted confirmation channel '{channel}'; raw spoken confirmation words "
                    "cannot authorize desktop actions in Part 6.4."
                ),
            )
        if not confirmation_id:
            raise VoiceInteractionError("VOICE_CONFIRMATION_REQUIRED", "Explicit confirmation ID is required.")

        now = time.monotonic()
        with self._lock:
            rec = self._records.get(confirmation_id)
            if rec is None:
                raise VoiceInteractionError("VOICE_CONFIRMATION_REQUIRED", "Unknown or expired voice confirmation token.")
            if rec.invalidated:
                raise VoiceInteractionError(
                    "VOICE_PROPOSAL_EXPIRED",
                    "Confirmation was invalidated by transcript correction, cancellation, or a newer request.",
                )
            if rec.consumed:
                raise VoiceInteractionError(
                    "VOICE_PROPOSAL_EXPIRED",
                    "Voice confirmation token has already been consumed.",
                )
            if now > rec.expires_monotonic:
                rec.invalidated = True
                raise VoiceInteractionError(
                    "VOICE_PROPOSAL_EXPIRED",
                    "Voice confirmation timed out; please review the transcript and confirm again.",
                )
            if rec.session_id != session_id:
                raise VoiceInteractionError(
                    "VOICE_CONTEXT_STALE",
                    "Cross-session voice confirmation attempt rejected.",
                )
            if rec.request_generation != request_generation:
                rec.invalidated = True
                raise VoiceInteractionError(
                    "VOICE_PROPOSAL_EXPIRED",
                    "Voice proposal became stale after a newer request generation.",
                )
            if (
                rec.transcript_id != proposal.transcript_id
                or rec.revision != proposal.revision
                or rec.proposal_id != proposal.proposal_id
                or rec.tool_id != proposal.tool_id
                or rec.arguments_hash != proposal.arguments_hash
                or rec.target_identity != proposal.target_identity
            ):
                rec.invalidated = True
                raise VoiceInteractionError(
                    "VOICE_PROPOSAL_EXPIRED",
                    "Voice proposal or reviewed transcript changed after confirmation was issued.",
                )
            rec.consumed = True
            rec.confirmation_channel = channel
            return rec
