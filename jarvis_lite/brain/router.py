"""Authoritative Phase 05 Part 5.1 deterministic rule-based fast command router."""

from __future__ import annotations

import difflib
import json
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jarvis_lite.brain.aliases import AliasResolver
from jarvis_lite.brain.ambiguity import detect_ambiguous_request
from jarvis_lite.brain.argument_parser import detect_script_locale
from jarvis_lite.brain.clarification import build_clarification
from jarvis_lite.brain.diagnostics import log_routing_decision
from jarvis_lite.brain.fallback import PlannerProvider
from jarvis_lite.brain.intent_catalog import IntentCatalog
from jarvis_lite.brain.models import (
    MatchConfidenceClass,
    MatchEvidence,
    RouteType,
    RoutingDecision,
    RoutingDecisionStatus,
    RoutingRequest,
    ToolProposal,
)
from jarvis_lite.brain.negation import classify_unquoted_safety
from jarvis_lite.brain.normalizer import CommandNormalizationError, normalize_for_routing
from jarvis_lite.brain.number_parser import NumericArgumentParser
from jarvis_lite.brain.planner import create_planner_provider
from jarvis_lite.brain.rule_matcher import DeterministicRuleMatcher
from jarvis_lite.brain.rule_registry import RuleRegistry
from jarvis_lite.brain.rules.applications import register_application_rules
from jarvis_lite.brain.rules.audio import register_audio_rules
from jarvis_lite.brain.rules.browser import register_browser_rules
from jarvis_lite.brain.rules.documents import register_document_rules
from jarvis_lite.brain.rules.files import register_file_rules
from jarvis_lite.brain.rules.general import register_general_rules
from jarvis_lite.brain.rules.text import register_text_rules
from jarvis_lite.brain.rules.voice import register_voice_rules
from jarvis_lite.brain.rules.windows import register_window_rules
from jarvis_lite.brain.rules.workflows import register_workflow_rules
from jarvis_lite.brain.schemas import validate_structured_json_payload
from jarvis_lite.brain.validation import build_validated_proposal
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.registry import ToolRegistry

if TYPE_CHECKING:
    from jarvis_lite.commands.registry import CommandRegistry


class BrainRouter:
    """Fast rule-based multilingual router producing validated proposals with zero execution side effects."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        command_registry: CommandRegistry | None = None,
        app_registry: ApplicationRegistry | None = None,
        config: JarvisConfig | None = None,
        planner_provider: PlannerProvider | None = None,
        project_root: Path | None = None,
        effective_profile: str = "balanced",
        logger: Any = None,
    ) -> None:
        self._tool_registry = tool_registry
        self._command_registry = command_registry
        self._config = config
        self._logger = logger
        preferred_browser = config.applications.preferred_browser if config else "google_chrome"

        self._aliases = AliasResolver(app_registry=app_registry, preferred_browser=preferred_browser)
        self._numbers = NumericArgumentParser()
        self._intent_catalog = IntentCatalog(tool_registry)
        self._rule_registry = RuleRegistry(
            intent_catalog=self._intent_catalog,
            tool_registry=tool_registry,
        )
        self._register_all_rules()
        self._matcher = DeterministicRuleMatcher(
            self._rule_registry,
            deps={"aliases": self._aliases, "numbers": self._numbers},
        )
        if planner_provider is not None:
            self._planner: PlannerProvider = planner_provider
        else:
            self._planner = create_planner_provider(
                config=config,
                project_root=project_root,
                effective_profile=effective_profile,
                logger=logger,
            )
        self._known_alias_tokens = self._aliases.all_known_tokens()
        self._structured_planner: Any = None

    @property
    def structured_planner(self) -> Any:
        if self._structured_planner is None:
            from jarvis_lite.brain.planning import StructuredPlannerOrchestrator

            svc = getattr(self._planner, "service", None)
            self._structured_planner = StructuredPlannerOrchestrator(
                tool_registry=self._tool_registry,
                config=self._config,
                model_service=svc,
                alias_resolver=self._aliases,
                logger=self._logger,
            )
        return self._structured_planner

    @property
    def intent_catalog(self) -> IntentCatalog:
        return self._intent_catalog

    @property
    def rule_registry(self) -> RuleRegistry:
        return self._rule_registry

    @property
    def alias_resolver(self) -> AliasResolver:
        return self._aliases

    @property
    def planner_provider(self) -> PlannerProvider:
        return self._planner

    def _register_all_rules(self) -> None:
        register_general_rules(self._rule_registry)
        register_workflow_rules(self._rule_registry)
        register_document_rules(self._rule_registry)
        register_text_rules(self._rule_registry)
        register_file_rules(self._rule_registry)
        register_audio_rules(self._rule_registry)
        register_voice_rules(self._rule_registry)
        register_browser_rules(self._rule_registry)
        register_window_rules(self._rule_registry)
        register_application_rules(self._rule_registry)

    def inspect_capabilities(self) -> dict[str, Any]:
        planner_status = self._planner.status() if hasattr(self._planner, "status") else None
        router_enabled = self._config.brain.router.enabled if (self._config and hasattr(self._config, "brain")) else True
        return {
            "router_enabled": router_enabled,
            "rules_first": True,
            "supported_locales": ["en", "hi", "hinglish"],
            "rule_count": len(self._rule_registry.list_rules(enabled_only=True)),
            "intent_count": len(self._intent_catalog.list_intents()),
            "tool_mapping_valid": len(self._tool_registry.validate_registry()) == 0,
            "planner_available": self._planner.is_available(),
            "planner_status": planner_status.status_label if planner_status else "NOT_IMPLEMENTED",
        }

    def route(
        self,
        request: RoutingRequest | str,
        context: Any = None,
        *,
        allow_planner_fallback: bool = True,
    ) -> RoutingDecision:
        """Deterministically route an instruction without calling any execution handlers."""
        t0 = time.perf_counter()
        req = (
            RoutingRequest(original_text="", structured_json_payload=request)
            if isinstance(request, dict)
            else (RoutingRequest(original_text=request) if isinstance(request, str) else request)
        )

        def _done(dec: RoutingDecision) -> RoutingDecision:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            final = RoutingDecision(
                request_id=dec.request_id,
                status=dec.status,
                route_type=dec.route_type,
                intent_id=dec.intent_id,
                matched_rule_id=dec.matched_rule_id,
                tool_proposal=dec.tool_proposal,
                existing_command_id=dec.existing_command_id,
                existing_command_args=dec.existing_command_args,
                existing_command_flags=dec.existing_command_flags,
                clarification=dec.clarification,
                evidence=dec.evidence,
                warnings=dec.warnings,
                error_code=dec.error_code,
                message=dec.message,
                duration_ms=elapsed,
                executed=False,
                suggestions=dec.suggestions,
                locale_detected=dec.locale_detected,
            )
            log_routing_decision(self._logger, final)
            return final

        # 0. Check cooperative cancellation before work
        cancel_tok = getattr(req, "cancellation_token", None) or getattr(context, "cancellation_token", None)
        if cancel_tok is not None and cancel_tok.is_set():
            return _done(
                RoutingDecision(
                    request_id=req.request_id,
                    status=RoutingDecisionStatus.CANCELLED,
                    route_type=RouteType.NO_ACTION,
                    error_code="CANCELLED",
                    message="Routing cancelled before evaluation.",
                )
            )

        cfg = self._config
        if context is not None and hasattr(context, "config_snapshot") and context.config_snapshot is not None:
            cfg = context.config_snapshot.config
        elif context is not None and hasattr(context, "config_manager"):
            try:
                cfg = context.config_manager.get_config()
            except Exception:  # noqa: BLE001
                pass

        # 1. Explicit strict JSON tool validation check (Case D checkpoint)
        stripped_raw = req.original_text.strip() if isinstance(req.original_text, str) else ""
        if req.structured_json_payload is not None or (stripped_raw.startswith("{") and stripped_raw.endswith("}")):
            raw_obj: str | dict[str, Any] = (
                req.structured_json_payload if req.structured_json_payload is not None else stripped_raw
            )
            jres = validate_structured_json_payload(
                raw_obj,
                tool_registry=self._tool_registry,
                config=cfg,
            )
            if not jres.valid:
                st = (
                    RoutingDecisionStatus.FEATURE_UNAVAILABLE
                    if not jres.feature_available
                    else RoutingDecisionStatus.INVALID_ARGUMENT
                )
                return _done(
                    RoutingDecision(
                        request_id=req.request_id,
                        status=st,
                        route_type=RouteType.NO_ACTION,
                        error_code=jres.error_code or "INVALID_REQUEST",
                        message=jres.message,
                    )
                )
            assert jres.tool_definition is not None and jres.validated_arguments is not None
            return _done(
                RoutingDecision(
                    request_id=req.request_id,
                    status=RoutingDecisionStatus.MATCHED,
                    route_type=RouteType.DETERMINISTIC_RULE,
                    matched_rule_id="structured_json_validated",
                    tool_proposal=ToolProposal(
                        tool_id=jres.tool_definition.tool_id,
                        arguments=jres.validated_arguments,
                        dry_run=req.dry_run,
                    ),
                    evidence=MatchEvidence(
                        confidence_class=MatchConfidenceClass.EXACT,
                        tool_exists=True,
                        reasons=("strict_json_validated",),
                    ),
                    message=f"Validated structured tool proposal '{jres.tool_definition.tool_id}'.",
                )
            )

        max_chars = cfg.brain.router.max_input_characters if (cfg and hasattr(cfg, "brain")) else 4096
        max_tokens = cfg.brain.router.max_tokens if (cfg and hasattr(cfg, "brain")) else 512

        # 2. Input validation, literal masking, tokenization, and grammar normalization
        try:
            normalized = normalize_for_routing(
                req.original_text,
                max_input_characters=max_chars,
                max_tokens=max_tokens,
                locale_hint=req.locale_hint,
                known_aliases=self._known_alias_tokens,
            )
        except CommandNormalizationError as exc:
            return _done(
                RoutingDecision(
                    request_id=req.request_id,
                    status=RoutingDecisionStatus.INVALID_ARGUMENT,
                    route_type=RouteType.NO_ACTION,
                    error_code=exc.error_code,
                    message=str(exc),
                )
            )

        dry_flag = bool(req.dry_run or normalized.dry_run)
        locale_det = detect_script_locale(normalized.masked_representation)
        session_id = getattr(getattr(context, "session_manager", None), "session_id", "") or getattr(req, "session_id", "")

        # 3. Literal-aware safety check (negation / conflicting corrections / unsupported compounds)
        # Allow emergency stop even if wording contains cancel words; check stop rule first
        stop_rule = self._rule_registry.get("general_stop_automation")
        if stop_rule is not None:
            stop_out = stop_rule.matcher(normalized, {"aliases": self._aliases, "numbers": self._numbers})
            if stop_out is not None and stop_out.tool_id == "automation.stop":
                proposal, vres = build_validated_proposal(
                    "automation.stop",
                    {},
                    tool_registry=self._tool_registry,
                    config=cfg,
                    dry_run=dry_flag,
                )
                if proposal is not None:
                    return _done(
                        RoutingDecision(
                            request_id=req.request_id,
                            status=RoutingDecisionStatus.MATCHED,
                            route_type=RouteType.SESSION_CONTROL,
                            intent_id=stop_out.intent_id,
                            matched_rule_id=stop_out.rule_id,
                            tool_proposal=proposal,
                            evidence=MatchEvidence(
                                confidence_class=MatchConfidenceClass.EXACT,
                                verb_matched=True,
                                full_grammar_matched=True,
                                tool_exists=True,
                                reasons=stop_out.evidence_reasons,
                            ),
                            message="Emergency automation cancellation proposed.",
                            locale_detected=locale_det,
                        )
                    )

        safety = classify_unquoted_safety(normalized.masked_representation)
        if safety.is_negated:
            return _done(
                RoutingDecision(
                    request_id=req.request_id,
                    status=RoutingDecisionStatus.NEGATED,
                    route_type=RouteType.NO_ACTION,
                    error_code=safety.error_code or "NEGATED_COMMAND",
                    message=safety.reason or "Negated instruction detected; no action proposed.",
                    locale_detected=locale_det,
                )
            )
        if safety.is_conflicting_correction:
            return _done(
                RoutingDecision(
                    request_id=req.request_id,
                    status=RoutingDecisionStatus.CLARIFICATION_REQUIRED,
                    route_type=RouteType.CLARIFICATION,
                    clarification=build_clarification(
                        originating_request_id=req.request_id,
                        conflicting_slots=("action",),
                        question=safety.reason or "Kripya clear instruction dein.",
                        session_id=session_id,
                    ),
                    error_code=safety.error_code,
                    message=safety.reason or "",
                    locale_detected=locale_det,
                )
            )
        if safety.is_compound:
            return _done(
                RoutingDecision(
                    request_id=req.request_id,
                    status=RoutingDecisionStatus.UNSUPPORTED,
                    route_type=RouteType.NO_ACTION,
                    error_code=safety.error_code or "COMPOUND_COMMAND_UNSUPPORTED",
                    message=safety.reason or "Compound multi-action requests are not supported yet.",
                    locale_detected=locale_det,
                )
            )

        # 4. Ambiguous demonstrative/underspecified target detection before guessing
        app_cands = tuple(a.app_id for a in self._aliases.app_registry.list_applications()[:5])
        amb = detect_ambiguous_request(
            normalized.masked_representation,
            request_id=req.request_id,
            session_id=session_id,
            permitted_app_candidates=app_cands,
            permitted_root_candidates=("desktop", "documents", "downloads", "projects"),
        )
        if amb.ambiguous and amb.clarification is not None:
            return _done(
                RoutingDecision(
                    request_id=req.request_id,
                    status=RoutingDecisionStatus.CLARIFICATION_REQUIRED,
                    route_type=RouteType.CLARIFICATION,
                    intent_id=amb.intent_id,
                    clarification=amb.clarification,
                    evidence=MatchEvidence(
                        confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
                        no_conflict=True,
                        reasons=("ambiguous_or_missing_target",),
                    ),
                    error_code="CLARIFICATION_REQUIRED",
                    message=amb.clarification.question,
                    locale_detected=locale_det,
                )
            )

        # 5. Deterministic Domain Rules Evaluation
        best, all_matches = self._matcher.match(normalized)
        if best is not None:
            # Check multiple conflicting non-conversational side effects on equal priority
            real_matches = [m for m in all_matches if not m.is_conversational_only]
            distinct_tools = {m.tool_id or m.existing_command_id for m in real_matches}
            if len(distinct_tools) > 1:
                same_pri = [
                    m
                    for m in real_matches
                    if (self._rule_registry.get(m.rule_id) and self._rule_registry.get(real_matches[0].rule_id))
                    and self._rule_registry.get(m.rule_id).priority == self._rule_registry.get(real_matches[0].rule_id).priority  # type: ignore[union-attr]
                ]
                if len({m.tool_id or m.existing_command_id for m in same_pri}) > 1:
                    return _done(
                        RoutingDecision(
                            request_id=req.request_id,
                            status=RoutingDecisionStatus.AMBIGUOUS,
                            route_type=RouteType.CLARIFICATION,
                            clarification=build_clarification(
                                originating_request_id=req.request_id,
                                conflicting_slots=("intent",),
                                question="Sir, yeh command ek se zyada actions se match ho raha hai; kripya specific bolein.",
                                permitted_candidates=tuple(sorted(distinct_tools)),
                                session_id=session_id,
                            ),
                            error_code="AMBIGUOUS_COMMAND",
                            message="Ambiguous command matched multiple distinct operations.",
                            locale_detected=locale_det,
                        )
                    )

            if best.clarification is not None:
                clr = build_clarification(
                    originating_request_id=req.request_id,
                    missing_slots=best.clarification.missing_slots,
                    conflicting_slots=best.clarification.conflicting_slots,
                    question=best.clarification.question,
                    permitted_candidates=best.clarification.permitted_candidates,
                    session_id=session_id,
                )
                return _done(
                    RoutingDecision(
                        request_id=req.request_id,
                        status=RoutingDecisionStatus.CLARIFICATION_REQUIRED,
                        route_type=RouteType.CLARIFICATION,
                        intent_id=best.intent_id,
                        matched_rule_id=best.rule_id,
                        clarification=clr,
                        error_code=best.error_code or "CLARIFICATION_REQUIRED",
                        message=clr.question,
                        locale_detected=locale_det,
                    )
                )

            if best.unsupported_reason:
                st = (
                    RoutingDecisionStatus.FALLBACK_REQUIRED
                    if best.is_conversational_only
                    else RoutingDecisionStatus.UNSUPPORTED
                )
                rt = RouteType.FUTURE_LOCAL_MODEL if best.is_conversational_only else RouteType.NO_ACTION
                return _done(
                    RoutingDecision(
                        request_id=req.request_id,
                        status=st,
                        route_type=rt,
                        intent_id=best.intent_id,
                        matched_rule_id=best.rule_id,
                        error_code=best.error_code or ("LOCAL_AI_UNAVAILABLE" if best.is_conversational_only else "UNSUPPORTED"),
                        message=best.unsupported_reason,
                        locale_detected=locale_det,
                    )
                )

            if best.invalid_argument:
                return _done(
                    RoutingDecision(
                        request_id=req.request_id,
                        status=RoutingDecisionStatus.INVALID_ARGUMENT,
                        route_type=RouteType.NO_ACTION,
                        intent_id=best.intent_id,
                        matched_rule_id=best.rule_id,
                        existing_command_id=best.tool_id,
                        error_code=best.error_code or "INVALID_ARGUMENT",
                        message=best.error_message,
                        locale_detected=locale_det,
                    )
                )

            if best.existing_command_id is not None:
                rt = (
                    RouteType.SESSION_CONTROL
                    if best.existing_command_id.startswith("session.")
                    else RouteType.EXISTING_COMMAND
                )
                return _done(
                    RoutingDecision(
                        request_id=req.request_id,
                        status=RoutingDecisionStatus.MATCHED,
                        route_type=rt,
                        intent_id=best.intent_id,
                        matched_rule_id=best.rule_id,
                        existing_command_id=best.existing_command_id,
                        existing_command_args=best.positional_args,
                        existing_command_flags=best.flags + (("--dry-run",) if dry_flag else ()),
                        evidence=MatchEvidence(
                            confidence_class=best.confidence_class,
                            verb_matched=True,
                            full_grammar_matched=True,
                            reasons=best.evidence_reasons,
                        ),
                        message=f"Matched existing command '{best.existing_command_id}'.",
                        locale_detected=locale_det,
                    )
                )

            if best.tool_id is not None:
                proposal, vres = build_validated_proposal(
                    best.tool_id,
                    best.arguments,
                    tool_registry=self._tool_registry,
                    config=cfg,
                    dry_run=dry_flag,
                    metadata={"intent_id": best.intent_id, "rule_id": best.rule_id},
                )
                if proposal is None:
                    if not vres.feature_available:
                        return _done(
                            RoutingDecision(
                                request_id=req.request_id,
                                status=RoutingDecisionStatus.FEATURE_UNAVAILABLE,
                                route_type=RouteType.NO_ACTION,
                                intent_id=best.intent_id,
                                matched_rule_id=best.rule_id,
                                error_code=vres.error_code or "FEATURE_DISABLED",
                                message=vres.message,
                                locale_detected=locale_det,
                            )
                        )
                    return _done(
                        RoutingDecision(
                            request_id=req.request_id,
                            status=RoutingDecisionStatus.INVALID_ARGUMENT,
                            route_type=RouteType.NO_ACTION,
                            intent_id=best.intent_id,
                            matched_rule_id=best.rule_id,
                            error_code=vres.error_code or "INVALID_ARGUMENT",
                            message=vres.message,
                            locale_detected=locale_det,
                        )
                    )

                if (
                    str(req.input_source).upper() == "VOICE"
                    and proposal.tool_id != "automation.stop"
                    and (
                        req.recognition_uncertain
                        or (req.recognition_confidence is not None and float(req.recognition_confidence) < 0.5)
                    )
                ):
                    return _done(
                        RoutingDecision(
                            request_id=req.request_id,
                            status=RoutingDecisionStatus.CLARIFICATION_REQUIRED,
                            route_type=RouteType.CLARIFICATION,
                            intent_id=best.intent_id,
                            matched_rule_id=best.rule_id,
                            clarification=build_clarification(
                                originating_request_id=req.request_id,
                                missing_slots=("confirmation",),
                                question="Voice transcript confidence is low. Please repeat or confirm your command.",
                                session_id=session_id,
                            ),
                            error_code="VOICE_RECOGNITION_UNCERTAIN",
                            message="Voice input marked uncertain; clarification required before action.",
                            locale_detected=locale_det,
                        )
                    )

                return _done(
                    RoutingDecision(
                        request_id=req.request_id,
                        status=RoutingDecisionStatus.MATCHED,
                        route_type=RouteType.DETERMINISTIC_RULE,
                        intent_id=best.intent_id,
                        matched_rule_id=best.rule_id,
                        tool_proposal=proposal,
                        evidence=MatchEvidence(
                            confidence_class=best.confidence_class,
                            verb_matched=True,
                            target_present=bool(best.arguments),
                            numeric_valid=True,
                            full_grammar_matched=True,
                            tool_exists=True,
                            reasons=best.evidence_reasons,
                        ),
                        message=f"Matched rule '{best.rule_id}' -> tool '{proposal.tool_id}'.",
                        locale_detected=locale_det,
                    )
                )

        # 6. Exact legacy CommandRegistry fallback (explicit CLI phrases like 'config summary', 'profile auto', etc.)
        if self._command_registry is not None:
            from jarvis_lite.commands.parser import parse_command
            from jarvis_lite.commands.router import CommandRouter

            parsed_legacy = parse_command(
                req.original_text,
                normalized.command_representation,
                self._command_registry.all_matchable_phrases(),
            )
            legacy_res = CommandRouter(self._command_registry, suggestion_limit=3).route(parsed_legacy)
            if legacy_res.definition is not None:
                # Prevent greedy 'help' prefix from hijacking long natural-language sentences
                if (
                    legacy_res.definition.command_id == "general.help"
                    and len(parsed_legacy.positional_args) > 2
                ) or legacy_res.definition.command_id.startswith("files."):
                    legacy_res = None
            if legacy_res is not None and legacy_res.definition is not None:
                if legacy_res.status.value == "UNAVAILABLE":
                    return _done(
                        RoutingDecision(
                            request_id=req.request_id,
                            status=RoutingDecisionStatus.FEATURE_UNAVAILABLE,
                            route_type=RouteType.NO_ACTION,
                            existing_command_id=legacy_res.definition.command_id,
                            error_code=legacy_res.error_code or "NOT_IMPLEMENTED",
                            message=legacy_res.message,
                            locale_detected=locale_det,
                        )
                    )
                if legacy_res.status.value == "MATCHED":
                    return _done(
                        RoutingDecision(
                            request_id=req.request_id,
                            status=RoutingDecisionStatus.MATCHED,
                            route_type=RouteType.EXISTING_COMMAND,
                            matched_rule_id=f"legacy_cmd_{legacy_res.definition.command_id.replace('.', '_')}",
                            existing_command_id=legacy_res.definition.command_id,
                            existing_command_args=parsed_legacy.positional_args,
                            existing_command_flags=parsed_legacy.flags + (("--dry-run",) if dry_flag and "--dry-run" not in parsed_legacy.flags else ()),
                            evidence=MatchEvidence(
                                confidence_class=MatchConfidenceClass.EXACT,
                                full_grammar_matched=True,
                                reasons=("legacy_command_registry_matched",),
                            ),
                            message=f"Matched registered command '{legacy_res.definition.command_id}'.",
                            locale_detected=locale_det,
                        )
                    )

        # 7. Advisory-only suggestions (allow_fuzzy_execution = false) -> Future local AI fallback (disabled in Part 5.1)
        suggestions: tuple[str, ...] = ()
        if self._command_registry is not None:
            phrases: list[str] = []
            for cmd in self._command_registry.get_available_commands():
                phrases.extend(cmd.aliases)
            suggestions = tuple(
                dict.fromkeys(
                    difflib.get_close_matches(
                        normalized.masked_representation.lower(),
                        phrases,
                        n=3,
                        cutoff=0.55,
                    )
                )
            )

        if allow_planner_fallback and self._planner.is_available():
            planned = self._planner.propose(req, context)
            if planned is not None:
                return _done(planned)

        return _done(
            RoutingDecision(
                request_id=req.request_id,
                status=RoutingDecisionStatus.FALLBACK_REQUIRED,
                route_type=RouteType.FUTURE_LOCAL_MODEL,
                error_code="LOCAL_AI_UNAVAILABLE",
                message=(
                    "No deterministic rule matched this request, and the local AI model is currently disabled or unavailable."
                    + (f' Did you mean "{suggestions[0]}"?' if suggestions else "")
                ),
                suggestions=suggestions,
                locale_detected=locale_det,
            )
        )

    def preview_with_model(
        self,
        request: RoutingRequest | str,
        context: Any = None,
    ) -> dict[str, Any]:
        """Explicit preview-only hybrid entrypoint: deterministic fast path first, bounded LLM preview only if unresolved."""
        decision = self.route(request, context)
        if decision.matched_rule_id == "local_model_preview":
            return {
                "used_model": decision.error_code is None,
                "preview_only": True,
                "tool_execution_performed": False,
                "routing_decision": decision.to_dict(),
                "model_inference": {
                    "status": "OK" if decision.error_code is None else "FAILED",
                    "generated_text": decision.message if decision.error_code is None else "",
                    "error_code": decision.error_code,
                    "inference_duration_ms": decision.duration_ms,
                    "untrusted_preview": True,
                    "tool_execution_performed": False,
                },
            }
        if decision.status != RoutingDecisionStatus.FALLBACK_REQUIRED:
            return {
                "used_model": False,
                "preview_only": True,
                "tool_execution_performed": False,
                "routing_decision": decision.to_dict(),
                "model_inference": None,
            }

        req = (
            request
            if isinstance(request, RoutingRequest)
            else RoutingRequest(original_text=request)
        )
        svc = getattr(self._planner, "service", None)
        if svc is None or not self._planner.is_available():
            st = svc.inspect_status(verify_assets=False) if svc is not None else {}
            flags = st.get("flags", {}) if isinstance(st, dict) else {}
            err_code = "MODEL_DISABLED" if not flags.get("CONFIGURED") else "LOCAL_AI_UNAVAILABLE"
            msg = (
                "Local AI model is currently disabled in configuration ([ai].enabled = false)."
                if err_code == "MODEL_DISABLED"
                else "Local AI model assets or runtime are not currently available."
            )
            return {
                "used_model": False,
                "preview_only": True,
                "tool_execution_performed": False,
                "routing_decision": decision.to_dict(),
                "model_inference": {
                    "status": "DISABLED",
                    "error_code": err_code,
                    "message": msg,
                },
            }

        from jarvis_lite.brain.local_model.models import GenerationMode, InferenceRequest

        cancel_tok = getattr(context, "cancellation_token", None)
        inf_res = svc.generate(
            InferenceRequest(
                request_id=req.request_id,
                input_text=req.original_text,
                generation_mode=GenerationMode.CHAT_PREVIEW,
                locale_hint=req.locale_hint,
                cancellation_token=cancel_tok,
            ),
            allow_when_disabled=False,
        )
        return {
            "used_model": inf_res.status == "OK",
            "preview_only": True,
            "tool_execution_performed": False,
            "routing_decision": decision.to_dict(),
            "model_inference": inf_res.to_dict(),
        }

    def plan_with_model(
        self,
        request: RoutingRequest | str,
        context: Any = None,
        *,
        allow_execution_queueing: bool = False,
        require_planner_enabled: bool = False,
    ) -> dict[str, Any]:
        """Rules-first structured planning: fast path runs first; eligible unresolved prompts invoke local planner."""
        req = request if isinstance(request, RoutingRequest) else RoutingRequest(original_text=request)
        decision = self.route(req, context, allow_planner_fallback=False)
        if decision.status != RoutingDecisionStatus.FALLBACK_REQUIRED:
            return {
                "used_model": False,
                "plan_only": not allow_execution_queueing,
                "tool_execution_performed": False,
                "routing_decision": decision.to_dict(),
                "planner_result": None,
            }

        session_id = "plan-only"
        if context is not None and hasattr(context, "session_manager") and context.session_manager is not None:
            session_id = str(context.session_manager.session_id)
        cancel_tok = getattr(context, "cancellation_token", None)

        plan_res = self.structured_planner.plan_request(
            user_text=req.original_text,
            request_id=req.request_id,
            session_id=session_id,
            allow_execution_queueing=allow_execution_queueing,
            require_planner_enabled=require_planner_enabled,
            cancellation_token=cancel_tok,
        )
        return {
            "used_model": bool(plan_res.get("ok") or plan_res.get("generation")),
            "plan_only": not allow_execution_queueing,
            "tool_execution_performed": False,
            "routing_decision": decision.to_dict(),
            "planner_result": plan_res,
        }

    def decision_to_json(self, decision: RoutingDecision, *, indent: int = 2) -> str:
        return json.dumps(decision.to_dict(), indent=indent, ensure_ascii=False)
