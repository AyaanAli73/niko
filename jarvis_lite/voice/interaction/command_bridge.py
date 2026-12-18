"""Trusted VOICE CommandRequest construction, BrainRouter/Qwen grounding bridge, and ToolExecutor dispatch."""

from __future__ import annotations

import time
import uuid
from typing import Any

from jarvis_lite.brain.models import (
    MatchConfidenceClass,
    MatchEvidence,
    RouteType,
    RoutingDecision,
    RoutingDecisionStatus,
    RoutingRequest,
    ToolProposal,
)
from jarvis_lite.brain.planning.authorization import format_confirmation_prompt
from jarvis_lite.commands.models import (
    CommandContext,
    CommandRequest,
    CommandResult,
    CommandResultStatus,
    InputSource,
)
from jarvis_lite.commands.service import CommandService
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.interaction.critical_token_guard import audit_critical_tokens
from jarvis_lite.voice.interaction.errors import VoiceInteractionError
from jarvis_lite.voice.interaction.execution_policy import (
    VoiceConfirmationManager,
    is_tool_destructive,
    resolve_voice_execution_mode,
)
from jarvis_lite.voice.interaction.models import (
    ReviewedTranscript,
    VoiceExecutionMode,
    VoicePipelineResult,
    VoicePipelineStatus,
    VoiceProposal,
    hash_canonical_arguments,
)
from jarvis_lite.voice.interaction.recognition_quality import assess_recognition_for_routing
from jarvis_lite.voice.interaction.transcript_review import TranscriptReviewCoordinator
from jarvis_lite.voice.interaction.voice_clarification import (
    build_voice_clarification,
    format_intent_ambiguity_clarification,
)
from jarvis_lite.voice.interaction.voice_session import VoiceCommandSession
from jarvis_lite.voice.normalization.models import NormalizedTranscript
from jarvis_lite.voice.normalization.normalization_service import VoiceTranscriptNormalizer
from jarvis_lite.voice.recognition.models import TranscriptResult


def _build_voice_confirmation_text(tool_id: str | None, args: dict[str, Any]) -> str:
    if not tool_id:
        return "Sir, kya ye action execute karna hai?"
    if tool_id == "apps.open":
        return f"Sir, '{args.get('alias', 'application')}' open karna hai. Confirm karein?"
    if tool_id == "audio.set_volume":
        return f"Sir, system volume {args.get('percent')}% par set karna hai. Confirm karein?"
    if tool_id in {"audio.increase_volume", "audio.decrease_volume"}:
        verb = "badhana" if "increase" in tool_id else "kam karna"
        return f"Sir, system volume {verb} hai ({args}). Confirm karein?"
    if tool_id == "browser.search_youtube":
        return f'Sir, YouTube par "{args.get("query", "")}" search karna hai. Confirm karein?'
    if tool_id == "browser.search_google":
        return f'Sir, Google par "{args.get("query", "")}" search karna hai. Confirm karein?'
    if tool_id == "text.type":
        return f'Sir, {args.get("target", "target")} mein "{args.get("text", "")}" type karna hai. Confirm karein?'
    if tool_id.startswith("windows."):
        return f"Sir, window action '{tool_id}' ({args}) chalana hai. Confirm karein?"
    return f"Sir, '{tool_id}' ({args}) execute karna hai. Confirm karein?"


def _validate_qwen_against_grounded_transcript(
    proposed_tool_id: str,
    proposed_args: dict[str, Any],
    norm: NormalizedTranscript,
) -> tuple[bool, str]:
    """Prevent Qwen fallback from overriding grounded transcript values or inventing missing targets."""
    if norm.is_negated or norm.is_confirmation_phrase:
        return False, "Qwen cannot propose positive or confirmed actions on negated/confirmation utterances."

    slots = norm.extracted_slots
    # Never allow Qwen to invent/replace grounded application alias
    if "application_alias" in slots and proposed_tool_id == "apps.open":
        if proposed_args.get("alias") != slots["application_alias"]:
            return False, (
                f"Qwen alias '{proposed_args.get('alias')}' contradicted grounded transcript alias '{slots['application_alias']}'."
            )
    if proposed_tool_id == "apps.open" and "application_alias" not in slots and not slots.get("service"):
        return False, "Qwen invented an application alias absent from grounded transcript."

    # Never allow Qwen to alter grounded numeric values
    if "numeric_value" in slots and "percent" in proposed_args:
        if proposed_args["percent"] != slots["numeric_value"]:
            return False, (
                f"Qwen number '{proposed_args['percent']}' contradicted grounded transcript value '{slots['numeric_value']}'."
            )
    if proposed_tool_id == "audio.set_volume" and "numeric_value" not in slots:
        return False, "Qwen invented a volume percentage absent from grounded transcript."

    # Never allow Qwen to rewrite grounded literal queries or typing content
    if "query" in slots and "query" in proposed_args and proposed_args["query"] != slots["query"]:
        return False, "Qwen modified protected literal search query."
    if "text" in slots and "text" in proposed_args and proposed_args["text"] != slots["text"]:
        return False, "Qwen modified protected literal typing content."

    return True, ""


class VoiceCommandBridge:
    """Connects normalized voice transcripts cleanly to BrainRouter, Qwen fallback, and ToolExecutor."""

    def __init__(
        self,
        *,
        command_service: CommandService,
        config: JarvisConfig,
        normalizer: VoiceTranscriptNormalizer | None = None,
        session: VoiceCommandSession | None = None,
        confirmations: VoiceConfirmationManager | None = None,
    ) -> None:
        self._cmd_svc = command_service
        self._config = config
        preferred_browser = config.applications.preferred_browser
        app_reg = command_service.brain_router.alias_resolver.app_registry
        self._normalizer = normalizer or VoiceTranscriptNormalizer(
            config=config.voice.normalization,
            app_registry=app_reg,
            preferred_browser=preferred_browser,
        )
        sess_id = command_service._session_manager.session_id
        self._session = session or VoiceCommandSession(session_id=sess_id)
        self._confirmations = confirmations or VoiceConfirmationManager(ttl_seconds=60.0)
        self._review = TranscriptReviewCoordinator(
            normalizer=self._normalizer,
            session=self._session,
            confirmations=self._confirmations,
        )
        self._proposal_decisions: dict[str, tuple[RoutingDecision, str]] = {}

    @property
    def session(self) -> VoiceCommandSession:
        return self._session

    @property
    def normalizer(self) -> VoiceTranscriptNormalizer:
        return self._normalizer

    @property
    def review_coordinator(self) -> TranscriptReviewCoordinator:
        return self._review

    @property
    def confirmation_manager(self) -> VoiceConfirmationManager:
        return self._confirmations

    def _effective_config(self) -> JarvisConfig:
        try:
            return self._cmd_svc._config_manager.get_config()
        except Exception:  # noqa: BLE001
            return self._config

    def _build_trusted_routing_request(
        self,
        *,
        reviewed: ReviewedTranscript,
        dry_run: bool,
        recognition_uncertain: bool = False,
    ) -> RoutingRequest:
        return RoutingRequest(
            original_text=reviewed.normalized.canonical_command_text or reviewed.reviewed_text,
            input_source=InputSource.VOICE.value,
            session_id=self._session.session_id,
            locale_hint=reviewed.normalized.language_hint,
            dry_run=dry_run,
            recognition_uncertain=recognition_uncertain,
        )

    def _route_reviewed(
        self,
        reviewed: ReviewedTranscript,
        *,
        recognition_uncertain: bool,
        cfg: JarvisConfig,
    ) -> VoicePipelineResult:
        t0 = time.perf_counter()
        req_id = f"vreq_{uuid.uuid4().hex[:10]}"
        exec_mode = resolve_voice_execution_mode(cfg)
        norm = reviewed.normalized

        if not cfg.voice.normalization.enabled:
            return VoicePipelineResult(
                request_id=req_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.BLOCKED,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                error_code="VOICE_EXECUTION_BLOCKED",
                message="Voice normalization is disabled in configuration.",
                routing_ms=(time.perf_counter() - t0) * 1000.0,
            )

        # 1. Critical token audit before attempting execution proposals
        audit = audit_critical_tokens(
            norm,
            recognition_uncertain=recognition_uncertain,
            reviewed_by_user=reviewed.reviewed_by_user,
        )
        if not audit.safe_to_route:
            if audit.error_code == "VOICE_REQUEST_CANCELLED":
                st = VoicePipelineStatus.CANCELLED
            elif audit.error_code == "TRANSCRIPT_EMPTY":
                st = VoicePipelineStatus.NO_SPEECH
            elif audit.error_code == "TRANSCRIPT_NEGATION_DETECTED":
                st = VoicePipelineStatus.NEGATED
            elif audit.error_code == "COMPOUND_COMMAND_UNSUPPORTED":
                st = VoicePipelineStatus.UNSUPPORTED
            elif audit.requires_clarification:
                st = VoicePipelineStatus.CLARIFICATION_REQUIRED
            elif audit.error_code in {"VOICE_EXECUTION_BLOCKED", "VOICE_CONFIRMATION_UNTRUSTED"}:
                st = VoicePipelineStatus.BLOCKED
            else:
                st = VoicePipelineStatus.FAILED

            clr = (
                build_voice_clarification(
                    category=audit.clarification_category or "INTENT_AMBIGUITY",
                    question=audit.clarification_question or "; ".join(audit.reasons),
                    norm=norm,
                    candidates=audit.candidates,
                )
                if audit.requires_clarification
                else None
            )
            return VoicePipelineResult(
                request_id=req_id,
                session_id=self._session.session_id,
                status=st,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                clarification=clr,
                error_code=audit.error_code,
                message=(clr.question if clr else ("; ".join(audit.reasons) or "Transcript not eligible for routing.")),
                warnings=norm.warnings,
                routing_ms=(time.perf_counter() - t0) * 1000.0,
            )

        # 2. Contextual follow-up resolution against trusted session state
        ctx_out = self._session.resolve_contextual_reference(norm, session_id=self._session.session_id)
        if ctx_out.matched:
            if not ctx_out.resolved or not ctx_out.tool_id:
                clr = build_voice_clarification(
                    category=ctx_out.clarification_category or "STALE_CONTEXT",
                    question=ctx_out.clarification_question or "Sir, context clarify karein.",
                    norm=norm,
                    candidates=ctx_out.clarification_candidates,
                )
                return VoicePipelineResult(
                    request_id=req_id,
                    session_id=self._session.session_id,
                    status=VoicePipelineStatus.CLARIFICATION_REQUIRED,
                    execution_mode=exec_mode,
                    reviewed_transcript=reviewed,
                    clarification=clr,
                    error_code=ctx_out.error_code,
                    message=clr.question,
                    warnings=norm.warnings,
                    routing_ms=(time.perf_counter() - t0) * 1000.0,
                )
            decision = RoutingDecision(
                request_id=req_id,
                status=RoutingDecisionStatus.MATCHED,
                route_type=RouteType.DETERMINISTIC_RULE,
                matched_rule_id="voice_session_context",
                tool_proposal=ToolProposal(
                    tool_id=ctx_out.tool_id,
                    arguments=dict(ctx_out.arguments),
                    dry_run=(exec_mode == VoiceExecutionMode.PREVIEW_ONLY),
                ),
                evidence=MatchEvidence(
                    confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                    tool_exists=True,
                    reasons=("verified_voice_session_context",),
                ),
                message=f"Resolved contextual target to '{ctx_out.tool_id}'.",
            )
            return self._finalize_matched_proposal(
                req_id=req_id,
                decision=decision,
                reviewed=reviewed,
                exec_mode=exec_mode,
                audit=audit,
                target_identity=ctx_out.target_identity,
                used_model=False,
                cfg=cfg,
                t0=t0,
            )

        # 3. Deterministic Phase 05 BrainRouter fast path (rules-first, never loads Qwen on clear matches!)
        canon_text = norm.canonical_command_text or reviewed.reviewed_text
        r_req = self._build_trusted_routing_request(
            reviewed=reviewed,
            dry_run=(exec_mode == VoiceExecutionMode.PREVIEW_ONLY),
            recognition_uncertain=False,  # Part 6.4 critical_token_guard already preserves & clarifies uncertainty cleanly
        )
        cmd_ctx = CommandContext(
            request=CommandRequest(
                original_text=reviewed.raw_text,
                normalized_text=canon_text,
                input_source=InputSource.VOICE,
                session_id=self._session.session_id,
                locale=norm.language_hint,
                request_id=req_id,
                metadata={
                    "transcript_id": reviewed.transcript_id,
                    "capture_id": reviewed.capture_id,
                    "utterance_id": reviewed.utterance_id,
                    "provider_id": reviewed.provider_id,
                    "revision": reviewed.revision,
                    "request_generation": self._session.request_generation,
                },
            ),
            config_manager=self._cmd_svc._config_manager,
            session_manager=self._cmd_svc._session_manager,
            registry=self._cmd_svc.registry,
            logger=self._cmd_svc._logger,
            services=self._cmd_svc._services,
        )
        decision = self._cmd_svc.brain_router.route(r_req, cmd_ctx, allow_planner_fallback=False)
        used_model = False

        # 4. Optional sequential Qwen structured fallback ONLY when unresolved & policy permits
        if (
            decision.status == RoutingDecisionStatus.FALLBACK_REQUIRED
            and cfg.voice.routing.enabled
            and cfg.voice.routing.allow_model_fallback
            and not audit.requires_clarification
        ):
            qwen_out = self._cmd_svc.brain_router.plan_with_model(
                RoutingRequest(
                    original_text=canon_text,
                    input_source=InputSource.CLI_ONESHOT.value,  # allow planner evaluation while retaining VOICE guard below
                    session_id=self._session.session_id,
                    locale_hint=norm.language_hint,
                    dry_run=(exec_mode == VoiceExecutionMode.PREVIEW_ONLY),
                ),
                cmd_ctx,
                allow_execution_queueing=False,
                require_planner_enabled=False,
            )
            prop_dict = qwen_out.get("proposal") if isinstance(qwen_out, dict) else None
            if (
                isinstance(qwen_out, dict)
                and qwen_out.get("validation_passed")
                and isinstance(prop_dict, dict)
                and prop_dict.get("tool_id")
            ):
                p_tid = str(prop_dict["tool_id"])
                p_args = dict(prop_dict.get("arguments") or {})
                ok_ground, ground_err = _validate_qwen_against_grounded_transcript(p_tid, p_args, norm)
                if not ok_ground:
                    return VoicePipelineResult(
                        request_id=req_id,
                        session_id=self._session.session_id,
                        status=VoicePipelineStatus.BLOCKED,
                        execution_mode=exec_mode,
                        reviewed_transcript=reviewed,
                        error_code="VOICE_EXECUTION_BLOCKED",
                        message=f"Rejected AI proposal contradicting grounded transcript: {ground_err}",
                        warnings=norm.warnings,
                        routing_ms=(time.perf_counter() - t0) * 1000.0,
                    )
                used_model = True
                decision = RoutingDecision(
                    request_id=req_id,
                    status=RoutingDecisionStatus.MATCHED,
                    route_type=RouteType.FUTURE_LOCAL_MODEL,
                    matched_rule_id="qwen_structured_voice_fallback",
                    tool_proposal=ToolProposal(
                        tool_id=p_tid,
                        arguments=p_args,
                        dry_run=(exec_mode == VoiceExecutionMode.PREVIEW_ONLY),
                    ),
                    evidence=MatchEvidence(
                        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
                        tool_exists=True,
                        reasons=("qwen_grounded_proposal",),
                    ),
                    message=format_confirmation_prompt(
                        type("_P", (), {"tool_id": p_tid, "arguments": p_args})()  # noqa: E501
                    ),
                )

        if decision.status == RoutingDecisionStatus.NEGATED:
            return VoicePipelineResult(
                request_id=req_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.NEGATED,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                error_code="TRANSCRIPT_NEGATION_DETECTED",
                message=decision.message or "Negated command blocked.",
                warnings=norm.warnings,
                routing_ms=(time.perf_counter() - t0) * 1000.0,
            )

        if decision.status in {RoutingDecisionStatus.CLARIFICATION_REQUIRED, RoutingDecisionStatus.AMBIGUOUS}:
            q_text = (
                decision.clarification.question
                if decision.clarification
                else (decision.message or "Sir, kripya target clear karein.")
            )
            cands = decision.clarification.permitted_candidates if decision.clarification else ()
            clr = format_intent_ambiguity_clarification(norm, options=cands, custom_question=q_text)
            return VoicePipelineResult(
                request_id=req_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.CLARIFICATION_REQUIRED,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                clarification=clr,
                error_code=decision.error_code or "TRANSCRIPT_INTENT_AMBIGUOUS",
                message=clr.question,
                warnings=norm.warnings,
                routing_ms=(time.perf_counter() - t0) * 1000.0,
            )

        if decision.status != RoutingDecisionStatus.MATCHED:
            st = (
                VoicePipelineStatus.UNSUPPORTED
                if decision.status in {RoutingDecisionStatus.UNSUPPORTED, RoutingDecisionStatus.FEATURE_UNAVAILABLE}
                else VoicePipelineStatus.FAILED
            )
            return VoicePipelineResult(
                request_id=req_id,
                session_id=self._session.session_id,
                status=st,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                error_code=decision.error_code or "VOICE_EXECUTION_BLOCKED",
                message=decision.message or "Could not map transcript cleanly to an eligible desktop tool.",
                warnings=norm.warnings,
                routing_ms=(time.perf_counter() - t0) * 1000.0,
            )

        target_id = ""
        if decision.tool_proposal is not None:
            args = decision.tool_proposal.arguments
            target_id = str(args.get("alias") or args.get("window_id") or args.get("target") or args.get("query") or decision.tool_proposal.tool_id)
        elif decision.existing_command_id:
            target_id = decision.existing_command_id

        return self._finalize_matched_proposal(
            req_id=req_id,
            decision=decision,
            reviewed=reviewed,
            exec_mode=exec_mode,
            audit=audit,
            target_identity=target_id,
            used_model=used_model,
            cfg=cfg,
            t0=t0,
        )

    def _finalize_matched_proposal(
        self,
        *,
        req_id: str,
        decision: RoutingDecision,
        reviewed: ReviewedTranscript,
        exec_mode: VoiceExecutionMode,
        audit: Any,
        target_identity: str,
        used_model: bool,
        cfg: JarvisConfig,
        t0: float,
    ) -> VoicePipelineResult:
        tool_id = decision.tool_proposal.tool_id if decision.tool_proposal else None
        cmd_id = decision.existing_command_id
        args = dict(decision.tool_proposal.arguments) if decision.tool_proposal else {}
        destructive = is_tool_destructive(tool_id)

        if destructive and not cfg.voice.routing.allow_destructive_voice_execution:
            return VoicePipelineResult(
                request_id=req_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.BLOCKED,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                error_code="VOICE_EXECUTION_BLOCKED",
                message=f"Destructive operation '{tool_id}' is blocked via voice execution policy.",
                warnings=reviewed.normalized.warnings,
                routing_ms=(time.perf_counter() - t0) * 1000.0,
            )

        prop_id = f"vprop_{uuid.uuid4().hex[:10]}"
        prompt_msg = _build_voice_confirmation_text(tool_id or cmd_id, args)
        vprop = VoiceProposal(
            proposal_id=prop_id,
            transcript_id=reviewed.transcript_id,
            revision=reviewed.revision,
            tool_id=tool_id,
            command_id=cmd_id,
            arguments=args,
            arguments_hash=hash_canonical_arguments(args),
            target_identity=target_identity or (tool_id or cmd_id or ""),
            is_destructive=destructive,
            confirmation_prompt=prompt_msg,
            source_route_type=decision.route_type.value,
            dry_run=(exec_mode == VoiceExecutionMode.PREVIEW_ONLY),
            used_model_fallback=used_model,
        )

        # If recognition uncertainty on numeric value triggered, stay at CLARIFICATION_REQUIRED with preview visible
        if audit.requires_clarification:
            clr = build_voice_clarification(
                category=audit.clarification_category or "RECOGNITION_UNCERTAINTY",
                question=audit.clarification_question or prompt_msg,
                norm=reviewed.normalized,
                candidates=audit.candidates,
            )
            return VoicePipelineResult(
                request_id=req_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.CLARIFICATION_REQUIRED,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                proposal=vprop,
                clarification=clr,
                error_code=audit.error_code or "TRANSCRIPT_RECOGNITION_UNCERTAIN",
                message=clr.question,
                warnings=reviewed.normalized.warnings,
                routing_ms=(time.perf_counter() - t0) * 1000.0,
            )

        if not cfg.voice.routing.enabled or exec_mode == VoiceExecutionMode.PREVIEW_ONLY:
            st = VoicePipelineStatus.PREVIEW_READY if cfg.voice.routing.enabled else VoicePipelineStatus.REVIEW_REQUIRED
            return VoicePipelineResult(
                request_id=req_id,
                session_id=self._session.session_id,
                status=st,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                proposal=vprop,
                error_code="VOICE_ROUTING_DISABLED" if not cfg.voice.routing.enabled else None,
                message=(
                    f"[Preview Only — Not Executed] {prompt_msg}"
                    if cfg.voice.routing.enabled
                    else f"[Voice Routing Disabled / Preview Only] {prompt_msg}"
                ),
                warnings=reviewed.normalized.warnings,
                routing_ms=(time.perf_counter() - t0) * 1000.0,
            )

        # Mode 2 (REVIEW_AND_CONFIRM): issue single-use bound confirmation token (no execution yet!)
        if tool_id is not None:
            conf = self._confirmations.issue(
                session_id=self._session.session_id,
                proposal=vprop,
                request_generation=self._session.request_generation,
            )
            self._proposal_decisions[prop_id] = (decision, reviewed.reviewed_text)
            return VoicePipelineResult(
                request_id=req_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.CONFIRMATION_REQUIRED,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                proposal=vprop,
                confirmation_id=conf.confirmation_id,
                error_code="VOICE_CONFIRMATION_REQUIRED",
                message=prompt_msg,
                warnings=reviewed.normalized.warnings,
                routing_ms=(time.perf_counter() - t0) * 1000.0,
            )

        return VoicePipelineResult(
            request_id=req_id,
            session_id=self._session.session_id,
            status=VoicePipelineStatus.PREVIEW_READY,
            execution_mode=exec_mode,
            reviewed_transcript=reviewed,
            proposal=vprop,
            message=f"[Command Preview Only] {cmd_id}: review required before execution.",
            warnings=reviewed.normalized.warnings,
            routing_ms=(time.perf_counter() - t0) * 1000.0,
        )

    def process_transcript_result(
        self,
        tr: TranscriptResult,
        *,
        display_mode: str | None = None,
    ) -> VoicePipelineResult:
        """Full Part 6.4 pipeline from Part 6.3 TranscriptResult through normalization & proposal preview."""
        cfg = self._effective_config()
        exec_mode = resolve_voice_execution_mode(cfg)
        qgate = assess_recognition_for_routing(tr)
        reviewed = self._review.prepare_from_result(tr, display_mode=display_mode)

        if not qgate.eligible_for_routing:
            st = (
                VoicePipelineStatus.CANCELLED
                if qgate.cancelled
                else (VoicePipelineStatus.NO_SPEECH if qgate.no_speech else VoicePipelineStatus.BLOCKED)
            )
            return VoicePipelineResult(
                request_id=f"vreq_{uuid.uuid4().hex[:10]}",
                session_id=self._session.session_id,
                status=st,
                execution_mode=exec_mode,
                reviewed_transcript=reviewed,
                error_code=qgate.error_code,
                message="; ".join(qgate.reasons),
                warnings=tuple(tr.warnings),
            )

        return self._route_reviewed(
            reviewed,
            recognition_uncertain=qgate.recognition_uncertain,
            cfg=cfg,
        )

    def process_raw_transcript_text(
        self,
        raw_text: str,
        *,
        language_hint: str = "auto",
        display_mode: str | None = None,
        quality_flags: tuple[str, ...] = (),
        reviewed_by_user: bool = False,
    ) -> VoicePipelineResult:
        """Normalize & route synthetic or reviewed transcript text (never auto-executes)."""
        cfg = self._effective_config()
        rev = self._review.prepare_from_raw_text(
            raw_text,
            language_hint=language_hint,
            quality_flags=quality_flags,
            display_mode=display_mode,
        )
        if reviewed_by_user:
            rev = ReviewedTranscript(
                transcript_id=rev.transcript_id,
                revision=rev.revision,
                raw_text=rev.raw_text,
                reviewed_text=rev.reviewed_text,
                display_text=rev.display_text,
                normalized=rev.normalized,
                reviewed_by_user=True,
                user_corrected=False,
            )
        return self._route_reviewed(rev, recognition_uncertain=bool(quality_flags), cfg=cfg)

    def correct_and_reprocess(
        self,
        previous: ReviewedTranscript,
        corrected_text: str,
        *,
        display_mode: str | None = None,
    ) -> VoicePipelineResult:
        """Apply explicit user transcript correction, invalidate prior proposals/confirmations, and rebuild preview."""
        cfg = self._effective_config()
        updated = self._review.apply_user_correction(previous, corrected_text, display_mode=display_mode)
        return self._route_reviewed(updated, recognition_uncertain=False, cfg=cfg)

    def confirm_and_execute(
        self,
        pipeline_result: VoicePipelineResult,
        *,
        confirmation_id: str | None,
        channel: str,
    ) -> VoicePipelineResult:
        """Verify trusted explicit confirmation & execute solely via CommandService -> ToolExecutor."""
        cfg = self._effective_config()
        exec_mode = resolve_voice_execution_mode(cfg)
        prop = pipeline_result.proposal
        rev = pipeline_result.reviewed_transcript

        if not cfg.voice.routing.enabled or exec_mode != VoiceExecutionMode.REVIEW_AND_CONFIRM:
            return VoicePipelineResult(
                request_id=pipeline_result.request_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.BLOCKED,
                execution_mode=exec_mode,
                reviewed_transcript=rev,
                proposal=prop,
                error_code="VOICE_EXECUTION_BLOCKED",
                message="Voice execution is blocked in preview_only / routing-disabled mode.",
            )

        if prop is None or rev is None or not prop.tool_id:
            return VoicePipelineResult(
                request_id=pipeline_result.request_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.BLOCKED,
                execution_mode=exec_mode,
                reviewed_transcript=rev,
                error_code="VOICE_EXECUTION_BLOCKED",
                message="No valid voice proposal available to execute.",
            )

        # Reject automatic confirmation when transcript is not verified reviewed after edit or blocked flags
        if rev.normalized.is_negated or rev.normalized.is_confirmation_phrase:
            return VoicePipelineResult(
                request_id=pipeline_result.request_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.BLOCKED,
                execution_mode=exec_mode,
                reviewed_transcript=rev,
                proposal=prop,
                error_code="VOICE_EXECUTION_BLOCKED",
                message="Negated or bare confirmation utterance cannot execute.",
            )

        try:
            self._confirmations.verify_and_consume(
                confirmation_id=confirmation_id,
                channel=channel,
                session_id=self._session.session_id,
                proposal=prop,
                request_generation=self._session.request_generation,
            )
        except VoiceInteractionError as exc:
            return VoicePipelineResult(
                request_id=pipeline_result.request_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.BLOCKED,
                execution_mode=exec_mode,
                reviewed_transcript=rev,
                proposal=prop,
                error_code=exc.error_code,
                message=exc.message,
            )

        saved = self._proposal_decisions.pop(prop.proposal_id, None)
        if saved is None:
            return VoicePipelineResult(
                request_id=pipeline_result.request_id,
                session_id=self._session.session_id,
                status=VoicePipelineStatus.BLOCKED,
                execution_mode=exec_mode,
                reviewed_transcript=rev,
                proposal=prop,
                error_code="VOICE_PROPOSAL_EXPIRED",
                message="Voice proposal is stale or already consumed.",
            )

        orig_decision, reviewed_text = saved
        exec_decision = RoutingDecision(
            request_id=orig_decision.request_id,
            status=RoutingDecisionStatus.MATCHED,
            route_type=orig_decision.route_type,
            intent_id=orig_decision.intent_id,
            matched_rule_id=orig_decision.matched_rule_id,
            tool_proposal=ToolProposal(
                tool_id=prop.tool_id,
                arguments=dict(prop.arguments),
                dry_run=False,
            ),
            message=orig_decision.message,
        )
        cmd_res: CommandResult = self._cmd_svc.execute_decision(
            exec_decision,
            raw_text=reviewed_text,
            input_source=InputSource.VOICE,
        )
        self._update_session_context_from_result(prop.tool_id, prop.arguments, cmd_res)
        self._session.record_turn_meta(
            transcript_id=rev.transcript_id,
            revision=rev.revision,
            status=cmd_res.status.value,
            tool_id=prop.tool_id,
        )

        st = (
            VoicePipelineStatus.EXECUTED
            if cmd_res.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}
            else VoicePipelineStatus.FAILED
        )
        return VoicePipelineResult(
            request_id=pipeline_result.request_id,
            session_id=self._session.session_id,
            status=st,
            execution_mode=exec_mode,
            reviewed_transcript=rev,
            proposal=prop,
            command_result=cmd_res,
            error_code=cmd_res.error_code,
            message=cmd_res.message,
            executed=(st == VoicePipelineStatus.EXECUTED),
        )

    def _update_session_context_from_result(
        self,
        tool_id: str,
        args: dict[str, Any],
        res: CommandResult,
    ) -> None:
        if res.status != CommandResultStatus.SUCCESS:
            return
        data = res.data if isinstance(res.data, dict) else {}
        observed = data.get("observed_state") if isinstance(data.get("observed_state"), dict) else data
        outcome = str(data.get("outcome") or "").upper()
        # Only positively verified outcomes become valid future context targets
        if outcome in {"UNVERIFIED", "FAILED", "CANCELLED", "PERMISSION_DENIED", "FEATURE_DISABLED"}:
            return

        if tool_id == "apps.open":
            win_id = observed.get("window_id") or observed.get("hwnd")
            if win_id is not None:
                self._session.record_verified_outcome(
                    target_type="window",
                    target_id=str(win_id),
                    display_label=str(args.get("alias") or "application"),
                    session_id=self._session.session_id,
                    verified=True,
                    metadata={"alias": args.get("alias")},
                )
        elif tool_id.startswith("windows.") and tool_id != "windows.close":
            win_id = args.get("window_id") or observed.get("window_id")
            if win_id is not None:
                self._session.record_verified_outcome(
                    target_type="window",
                    target_id=str(win_id),
                    display_label=str(observed.get("title") or win_id),
                    session_id=self._session.session_id,
                    verified=True,
                )
        elif tool_id == "windows.close":
            self._session.mark_stale("window")
        elif tool_id == "browser.search_youtube":
            page_id = observed.get("page_id")
            if page_id:
                self._session.record_verified_outcome(
                    target_type="youtube_search",
                    target_id=str(page_id),
                    display_label=str(args.get("query") or "YouTube search"),
                    session_id=self._session.session_id,
                    verified=True,
                    metadata={"page_id": str(page_id)},
                )
        elif tool_id == "browser.open_video_result" or tool_id.startswith("browser.media_"):
            page_id = observed.get("page_id") or args.get("page_id") or "default_media"
            self._session.record_verified_outcome(
                target_type="media_player",
                target_id=str(page_id),
                display_label=str(observed.get("title") or "YouTube player"),
                session_id=self._session.session_id,
                verified=True,
            )
        elif tool_id.startswith("files.search"):
            snap_id = observed.get("snapshot_id")
            if snap_id:
                self._session.record_verified_outcome(
                    target_type="file_search",
                    target_id=str(snap_id),
                    display_label=f"file_search:{args.get('root', '')}",
                    session_id=self._session.session_id,
                    verified=True,
                )
