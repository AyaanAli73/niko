"""Central ResponseService unifying personalities, templates, privacy, & TTS synthesis."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from jarvis_lite.commands.models import CommandResult
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.logging_setup import LOGGER_NAMESPACE
from jarvis_lite.responses.models import ResponseContext, ResponseKind, ResponseMessage
from jarvis_lite.responses.personality_registry import (
    PersonalityRegistry,
    resolve_address_tokens,
)
from jarvis_lite.responses.result_adapter import (
    adapt_action_result,
    adapt_command_result,
    is_confirmation_expired,
    sanitize_untrusted_text,
)
from jarvis_lite.responses.template_registry import (
    ResponseVariationSelector,
    TemplateRegistry,
    render_safe_template,
)
from jarvis_lite.tools.contracts import ActionResult
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.normalizer import SpeechPrivacyStatus
from jarvis_lite.voice.text_normalization.unicode_policy import classify_and_scan_protected_spans


class ResponseService:
    """Presentation-only engine turning verified results into multilingual spoken/display messages."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        active_generation: int = 1,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._logger = logging.getLogger(LOGGER_NAMESPACE)
        self._generation = int(active_generation)

        p_cfg = config.personality
        self._personalities = PersonalityRegistry(
            presets_path=(self._project_root / p_cfg.presets_path).resolve()
        )
        self._templates = TemplateRegistry(
            templates_dir=(self._project_root / p_cfg.templates_dir).resolve()
        )
        self._variation = ResponseVariationSelector(
            history_limit=p_cfg.recent_template_history,
            enabled=p_cfg.response_variation,
        )

    @property
    def personalities(self) -> PersonalityRegistry:
        return self._personalities

    @property
    def templates(self) -> TemplateRegistry:
        return self._templates

    @property
    def active_generation(self) -> int:
        return self._generation

    def bump_generation(self) -> int:
        self._generation += 1
        return self._generation

    def default_context(self, *, request_id: str = "", session_id: str = "") -> ResponseContext:
        p = self._config.personality
        return ResponseContext(
            request_id=request_id or f"req_{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            preferred_language=p.language,
            personality_id=p.preset,
            addressing_style=p.addressing_style,
            custom_address=p.custom_address,
            verbosity=p.verbosity,
            speech_enabled=bool(self._config.voice.tts.enabled),
            configuration_generation=self._generation,
        )

    def _voice_preset_for_locale(self, locale: str) -> str:
        tts = self._config.voice.tts
        return tts.hindi_preset if locale in {"hi", "hinglish"} else tts.english_preset

    def _is_kind_speech_eligible(self, kind: ResponseKind) -> bool:
        r_cfg = self._config.voice.tts.responses
        if kind in {ResponseKind.ERROR, ResponseKind.PERMISSION_DENIED, ResponseKind.RESOURCE_BLOCKED, ResponseKind.FEATURE_UNAVAILABLE}:
            return bool(r_cfg.speak_errors)
        if kind == ResponseKind.CLARIFICATION:
            return bool(r_cfg.speak_clarifications)
        if kind == ResponseKind.CONFIRMATION_REQUIRED:
            return bool(r_cfg.speak_confirmations)
        if kind in {ResponseKind.VERIFIED_SUCCESS, ResponseKind.ALREADY_COMPLETED, ResponseKind.PARTIAL_SUCCESS}:
            return bool(r_cfg.speak_success)
        return True

    def _sanitize_speech_text(self, text: str, *, locale: str) -> tuple[str, tuple[str, ...]]:
        p_status, spans = classify_and_scan_protected_spans(
            text,
            preserve_sensitive_values=False,
            allow_read_verbatim=False,
            hindi_preference=(locale == "hi"),
        )
        warnings: list[str] = []
        if p_status == SpeechPrivacyStatus.REDACTED:
            out = text
            for sp in reversed(spans):
                if sp.kind.startswith("sensitive_"):
                    out = out[: sp.start] + sp.spoken_placeholder + out[sp.end :]
            warnings.append("Sensitive credential redacted from speech output.")
            text = out

        max_chars = int(self._config.voice.tts.max_input_characters)
        if len(text) > max_chars:
            # Bounded summary without truncating negative/status prefix mid-word
            clipped = text[: max(20, max_chars - 3)].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."
            warnings.append(f"Spoken text bounded cleanly to <= {max_chars} chars.")
            return clipped, tuple(warnings)
        return text, tuple(warnings)

    def _render_template(
        self,
        *,
        kind: ResponseKind,
        operation_family: str,
        facts: dict[str, Any],
        context: ResponseContext,
        source_status: str,
        source_outcome: str,
        warnings: tuple[str, ...] = (),
        requires_confirmation: bool = False,
        deterministic_variant: int | None = None,
        speech_eligible_override: bool | None = None,
    ) -> ResponseMessage:
        loc = context.preferred_language if context.preferred_language in {"en", "hi", "hinglish"} else "hinglish"
        preset = self._personalities.get(context.personality_id)
        addr_lead, addr_comma = resolve_address_tokens(
            personality=preset,
            addressing_style=context.addressing_style,
            custom_address=context.custom_address,
            locale=loc,
        )
        render_facts = {
            **facts,
            "assistant_name": self._config.personality.assistant_name,
            "addr_lead": addr_lead,
            "addr_comma": addr_comma,
        }
        tmpl = self._templates.select_template(
            response_kind=kind,
            personality=preset.preset_id,
            locale=loc,
            operation_family=operation_family,
            facts=render_facts,
        )
        variant = self._variation.choose_variant(tmpl, deterministic_index=deterministic_variant)
        disp = render_safe_template(variant.display_template, render_facts)
        sp_raw = render_safe_template(variant.speech_template, render_facts)

        # Verbosity adjustment for minimal/concise without ever dropping negation/uncertainty/warnings
        if context.verbosity == "concise" and kind == ResponseKind.VERIFIED_SUCCESS and len(sp_raw) > 80:
            sp_raw = sp_raw.split(".", 1)[0].strip() + "."

        sp_clean, priv_w = self._sanitize_speech_text(sp_raw, locale=loc)
        eligible = (
            speech_eligible_override
            if speech_eligible_override is not None
            else self._is_kind_speech_eligible(kind)
        )
        return ResponseMessage(
            response_id=f"resp_{uuid.uuid4().hex[:10]}",
            request_id=context.request_id,
            response_kind=kind,
            template_id=tmpl.template_id,
            source_status=source_status,
            source_outcome=source_outcome,
            display_text=disp,
            speech_text=sp_clean,
            language=loc,
            personality_id=preset.preset_id,
            voice_preset_id=self._voice_preset_for_locale(loc),
            verified_facts=dict(facts),
            warnings=tuple(dict.fromkeys(warnings + priv_w)),
            requires_confirmation=requires_confirmation,
            speech_eligible=eligible,
            configuration_generation=context.configuration_generation,
        )

    def render_from_action_result(
        self,
        action_result: ActionResult,
        *,
        context: ResponseContext | None = None,
        deterministic_variant: int | None = None,
    ) -> ResponseMessage:
        ctx = context or self.default_context()
        loc = ctx.preferred_language if ctx.preferred_language in {"en", "hi", "hinglish"} else "hinglish"
        adapted = adapt_action_result(action_result, locale=loc, verbosity=ctx.verbosity)
        return self._render_template(
            kind=adapted.response_kind,
            operation_family=adapted.operation_family,
            facts=adapted.facts,
            context=ctx,
            source_status=adapted.source_status,
            source_outcome=adapted.source_outcome,
            warnings=adapted.warnings,
            requires_confirmation=adapted.requires_confirmation,
            deterministic_variant=deterministic_variant,
        )

    def render_from_command_result(
        self,
        command_result: CommandResult,
        *,
        context: ResponseContext | None = None,
        deterministic_variant: int | None = None,
    ) -> ResponseMessage:
        ctx = context or self.default_context(request_id=command_result.request_id)
        loc = ctx.preferred_language if ctx.preferred_language in {"en", "hi", "hinglish"} else "hinglish"
        adapted = adapt_command_result(command_result, locale=loc)
        return self._render_template(
            kind=adapted.response_kind,
            operation_family=adapted.operation_family,
            facts=adapted.facts,
            context=ctx,
            source_status=adapted.source_status,
            source_outcome=adapted.source_outcome,
            warnings=adapted.warnings,
            requires_confirmation=adapted.requires_confirmation,
            deterministic_variant=deterministic_variant,
        )

    def render_clarification(
        self,
        clarification: Any,
        *,
        context: ResponseContext | None = None,
    ) -> ResponseMessage:
        ctx = context or self.default_context()
        question = sanitize_untrusted_text(str(getattr(clarification, "question", "") or clarification))
        if not question:
            question = "Kripya apna command clear karein."
        cands = tuple(getattr(clarification, "permitted_candidates", ()) or ())
        if cands and len(cands) <= 5:
            opts = ", ".join(sanitize_untrusted_text(str(c)) for c in cands)
            question = f"{question} ({opts})"
        return self._render_template(
            kind=ResponseKind.CLARIFICATION,
            operation_family="default",
            facts={"question": question},
            context=ctx,
            source_status="CLARIFICATION",
            source_outcome="CLARIFICATION_REQUIRED",
        )

    def render_confirmation(
        self,
        pending_confirmation: Any,
        *,
        context: ResponseContext | None = None,
    ) -> ResponseMessage:
        ctx = context or self.default_context()
        if is_confirmation_expired(pending_confirmation):
            loc = ctx.preferred_language
            msg = (
                "Confirmation request expired; no action will be taken."
                if loc == "en"
                else ("पुष्टि का समय समाप्त हो गया है; कोई कार्य नहीं किया जाएगा।" if loc == "hi" else "Confirmation request expire ho gayi hai; koi action execute nahi hoga.")
            )
            return self._render_template(
                kind=ResponseKind.ERROR,
                operation_family="default",
                facts={"user_message": msg},
                context=ctx,
                source_status="EXPIRED",
                source_outcome="CONFIRMATION_EXPIRED",
                requires_confirmation=False,
                speech_eligible_override=False,
            )

        prompt = sanitize_untrusted_text(
            str(getattr(pending_confirmation, "confirmation_prompt", "") or getattr(pending_confirmation, "prompt", "") or "")
        )
        if not prompt:
            tool_id = sanitize_untrusted_text(str(getattr(pending_confirmation, "tool_id", "action")))
            prompt = f"Confirm {tool_id}?"
        return self._render_template(
            kind=ResponseKind.CONFIRMATION_REQUIRED,
            operation_family="default",
            facts={"confirmation_prompt": prompt},
            context=ctx,
            source_status="REQUIRES_CONFIRMATION",
            source_outcome="CONFIRMATION_REQUIRED",
            requires_confirmation=True,
        )

    def render_acknowledgement(
        self,
        *,
        context: ResponseContext | None = None,
        deterministic_variant: int | None = None,
    ) -> ResponseMessage:
        ctx = context or self.default_context()
        return self._render_template(
            kind=ResponseKind.ACKNOWLEDGEMENT,
            operation_family="default",
            facts={},
            context=ctx,
            source_status="ACKNOWLEDGED",
            source_outcome="ACKNOWLEDGED",
            deterministic_variant=deterministic_variant,
        )

    def render_greeting(
        self,
        *,
        context: ResponseContext | None = None,
        now_local: datetime | None = None,
    ) -> ResponseMessage:
        ctx = context or self.default_context()
        now = now_local or datetime.now().astimezone()
        hr = now.hour
        loc = ctx.preferred_language
        if loc == "hi":
            tg = "सुप्रभात" if hr < 12 else ("नमस्कार" if hr < 17 else "शुभ संध्या")
        elif loc == "hinglish":
            tg = "Good morning" if hr < 12 else ("Good afternoon" if hr < 17 else "Namaste")
        else:
            tg = "Good morning" if hr < 12 else ("Good afternoon" if hr < 17 else "Good evening")
        return self._render_template(
            kind=ResponseKind.GREETING,
            operation_family="default",
            facts={"time_greeting": tg},
            context=ctx,
            source_status="GREETING",
            source_outcome="READY",
        )

    def speak_response(
        self,
        response: ResponseMessage,
        *,
        tts_service: Any,
        play: bool = False,
        cancel_token: Any = None,
    ) -> Any:
        """Send eligible, non-obsolete ResponseMessage to existing Part 7.1/7.2 TTS pipeline."""
        from jarvis_lite.voice.synthesis.models import SpeechResult, TtsSynthesisStatus

        if is_cancel_triggered(cancel_token) or response.configuration_generation != self._generation:
            return SpeechResult(
                request_id=response.request_id,
                provider_id="cancelled",
                model_id="",
                voice_id="",
                language=response.language,
                status=TtsSynthesisStatus.CANCELLED,
                error_code="TTS_CANCELLED",
                message="Obsolete or cancelled response excluded from speech playback.",
            )
        if not response.speech_eligible or not self._config.voice.tts.enabled:
            return SpeechResult(
                request_id=response.request_id,
                provider_id="disabled",
                model_id="",
                voice_id="",
                language=response.language,
                status=TtsSynthesisStatus.DISABLED,
                error_code="TTS_DISABLED",
                message="Speech disabled or response marked text-only.",
            )

        return tts_service.speak_text(
            response.speech_text,
            language=response.language,
            preset_id=response.voice_preset_id,
            speed=float(self._config.voice.tts.speed),
            play=play,
            cancel_token=cancel_token,
        )

    def speak_response_async(
        self,
        response: ResponseMessage,
        *,
        tts_service: Any,
        play: bool = True,
        cancel_token: Any = None,
        expires_at: str | None = None,
    ) -> Any:
        """Schedule eligible ResponseMessage asynchronously through bounded priority queue."""
        from concurrent.futures import Future

        from jarvis_lite.voice.playback import (
            SpeechLifecycleState,
            SpeechPlaybackResult,
            SpeechPriority,
        )

        prio_map = {
            ResponseKind.CONFIRMATION_REQUIRED: SpeechPriority.CONFIRMATION,
            ResponseKind.CLARIFICATION: SpeechPriority.CLARIFICATION,
            ResponseKind.PERMISSION_DENIED: SpeechPriority.CRITICAL_NOTICE,
            ResponseKind.RESOURCE_BLOCKED: SpeechPriority.CRITICAL_NOTICE,
            ResponseKind.ERROR: SpeechPriority.FINAL_RESULT,
            ResponseKind.VERIFIED_SUCCESS: SpeechPriority.FINAL_RESULT,
            ResponseKind.ALREADY_COMPLETED: SpeechPriority.FINAL_RESULT,
            ResponseKind.PARTIAL_SUCCESS: SpeechPriority.FINAL_RESULT,
            ResponseKind.UNVERIFIED_RESULT: SpeechPriority.FINAL_RESULT,
            ResponseKind.ACKNOWLEDGEMENT: SpeechPriority.ACKNOWLEDGEMENT,
            ResponseKind.PROCESSING: SpeechPriority.OPTIONAL_PROGRESS,
        }
        if is_cancel_triggered(cancel_token) or response.configuration_generation != self._generation:
            fut: Future[SpeechPlaybackResult] = Future()
            fut.set_result(
                SpeechPlaybackResult(
                    job_id="cancelled_pre_queue",
                    status=SpeechLifecycleState.CANCELLED,
                    error_code="TTS_CANCELLED",
                )
            )
            return fut
        if not response.speech_eligible or not self._config.voice.tts.enabled:
            fut2: Future[SpeechPlaybackResult] = Future()
            fut2.set_result(
                SpeechPlaybackResult(
                    job_id="disabled_pre_queue",
                    status=SpeechLifecycleState.FAILED,
                    error_code="TTS_DISABLED",
                )
            )
            return fut2
        return tts_service.speak_async(
            response.speech_text,
            request_id=response.request_id,
            response_id=response.response_id,
            response_kind=response.response_kind.value,
            language=response.language,
            personality_id=response.personality_id,
            voice_preset_id=response.voice_preset_id,
            speed=float(self._config.voice.tts.speed),
            priority=prio_map.get(response.response_kind, SpeechPriority.CONVERSATIONAL_REPLY),
            expires_at=expires_at,
            cancel_token=cancel_token,
            play=play,
        )
