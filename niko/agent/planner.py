"""Deterministic + Local Qwen multi-step planner (Phase 09 Part 9.2)."""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Any

from niko.agent.errors import AgentError
from niko.agent.plan_schema import (
    PlanOutputType,
    PlanProposal,
    PlanStep,
    ValidatedPlan,
    build_plan_proposal_from_dict,
    parse_plan_json,
)
from niko.agent.plan_validator import PlanValidator
from niko.brain.local_model.models import GenerationMode, InferenceRequest
from niko.config.schema import NikoConfig
from niko.tools.registry import ToolRegistry

_QUOTED_SPAN_RE = re.compile(r'"([^"]*)"|\'([^\']*)\'')
_CLAUSE_SPLIT_RE = re.compile(r"\s*(?:,|;|\band\s+then\b|\bthen\b|\band\b|\baur\b|\bphir\b|\buske\s+baad\b)\s*", re.IGNORECASE)
_DESTRUCTIVE_RE = re.compile(
    r"\b(delete\s+all|wipe|format\s+drive|rm\s+-rf|erase\s+everything|shutdown\s+without|disable\s+defender|bypass\s+uac)\b",
    re.IGNORECASE,
)
_VAGUE_RE = re.compile(
    r"\b(that\s+thing|do\s+the\s+thing|open\s+it|usko\s+kholo|wo\s+karo|something)\b",
    re.IGNORECASE,
)


class ComplexityClass(str, Enum):
    SINGLE_STEP = "SINGLE_STEP"
    COMPOUND_DETERMINISTIC = "COMPOUND_DETERMINISTIC"
    MULTI_STEP_REASONING = "MULTI_STEP_REASONING"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    UNSUPPORTED_OR_BLOCKED = "UNSUPPORTED_OR_BLOCKED"


@dataclass(frozen=True)
class PlanningResult:
    status: str  # READY | CLARIFICATION_REQUIRED | UNSUPPORTED | FALLBACK_REQUIRED | FAILED
    complexity: ComplexityClass
    proposal: PlanProposal | None = None
    validated_plan: ValidatedPlan | None = None
    fallback_required: bool = False
    used_model: bool = False
    planner_source: str = "deterministic"
    clarification_question: str = ""
    unsupported_reason: str = ""
    error_code: str | None = None
    errors: tuple[str, ...] = ()
    elapsed_ms: float = 0.0


def _protect_quotes(text: str) -> tuple[str, dict[str, str]]:
    """Replace quoted literals with placeholders so clause splitting preserves them verbatim."""
    mapping: dict[str, str] = {}

    def _repl(match: re.Match[str]) -> str:
        token = f"__QLIT_{len(mapping)}__"
        val = match.group(1) if match.group(1) is not None else match.group(2)
        mapping[token] = val
        return token

    protected = _QUOTED_SPAN_RE.sub(_repl, text)
    return protected, mapping


def _restore_quotes(text: str, mapping: dict[str, str]) -> str:
    out = text
    for tok, val in mapping.items():
        out = out.replace(tok, val)
    return out.strip()


def _split_compound_clauses(text: str) -> tuple[list[str], dict[str, str]]:
    protected, mapping = _protect_quotes(text)
    # Keep "Tom and Jerry" intact after "for ..." when followed by another verb clause or end
    raw_clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(protected) if c and c.strip()]
    merged: list[str] = []
    for clause in raw_clauses:
        restored = _restore_quotes(clause, mapping)
        if merged and re.search(r"\b(?:search|find|play|type|open)\b", merged[-1], re.IGNORECASE) and not re.search(
            r"\b(?:open|launch|kholo|search|khojo|dhundho|play|chalao|type|likho|click|mute|unmute|volume|focus|close)\b",
            restored,
            re.IGNORECASE,
        ):
            # Re-attach phrase like "Jerry" in "search YouTube for Tom and Jerry"
            merged[-1] = f"{merged[-1]} and {restored}"
        else:
            merged.append(restored)
    return merged, mapping


def classify_instruction_complexity(text: str) -> ComplexityClass:
    cleaned = text.strip()
    if not cleaned:
        return ComplexityClass.CLARIFICATION_REQUIRED
    if _DESTRUCTIVE_RE.search(cleaned):
        return ComplexityClass.UNSUPPORTED_OR_BLOCKED
    if _VAGUE_RE.search(cleaned):
        return ComplexityClass.CLARIFICATION_REQUIRED

    clauses, _ = _split_compound_clauses(cleaned)
    if len(clauses) <= 1:
        # Check if single clause is clearly supported deterministically
        if _match_single_clause(cleaned, step_id="s1", depends_on=()) is not None:
            return ComplexityClass.SINGLE_STEP
        return ComplexityClass.MULTI_STEP_REASONING

    if all(_match_single_clause(c, step_id=f"s{i + 1}", depends_on=()) is not None for i, c in enumerate(clauses)):
        return ComplexityClass.COMPOUND_DETERMINISTIC
    return ComplexityClass.MULTI_STEP_REASONING


def _match_single_clause(clause: str, *, step_id: str, depends_on: tuple[str, ...], last_app: str = "") -> PlanStep | None:
    low = clause.strip().lower()

    # Browser launch
    if re.search(r"^(?:open|launch|start)\s+(?:google\s+)?chrome$|^chrome\s+(?:kholo|chalao)$", low):
        return PlanStep(
            step_id=step_id,
            tool_id="browser.launch",
            arguments={},
            depends_on=depends_on,
            expected_outcome="Managed Chrome browser session is open.",
            description="Launch managed Chrome browser.",
        )

    # YouTube search
    yt_match = re.match(
        r"^(?:search\s+youtube\s+for|youtube\s+(?:pe|par|on)\s+search(?:\s+karo)?|youtube\s+search)\s+(.+)$",
        clause.strip(),
        re.IGNORECASE,
    )
    if not yt_match:
        yt_match = re.match(
            r"^youtube\s+(?:pe|par)\s+(.+?)\s+(?:search\s+karo|khojo|dhundho)$",
            clause.strip(),
            re.IGNORECASE,
        )
    if yt_match:
        query = yt_match.group(1).strip().strip("\"'")
        if query:
            return PlanStep(
                step_id=step_id,
                tool_id="browser.search_youtube",
                arguments={"query": query},
                depends_on=depends_on,
                expected_outcome=f"YouTube search results for '{query}' are loaded.",
                description=f"Search YouTube for '{query}'.",
            )

    # Google search
    gg_match = re.match(
        r"^(?:search\s+google\s+for|google\s+(?:pe|par)\s+search(?:\s+karo)?|google\s+search)\s+(.+)$",
        clause.strip(),
        re.IGNORECASE,
    )
    if gg_match:
        query = gg_match.group(1).strip().strip("\"'")
        if query:
            return PlanStep(
                step_id=step_id,
                tool_id="browser.search_google",
                arguments={"query": query},
                depends_on=depends_on,
                expected_outcome=f"Google search results for '{query}' are loaded.",
                description=f"Search Google for '{query}'.",
            )

    # Play/open numbered video result (e.g. "Play video result 2", "Open result 1")
    num_play_match = re.match(r"^(?:play|open)\s+(?:video\s+)?result\s+(\d+)$", low)
    if num_play_match:
        idx = max(1, int(num_play_match.group(1)))
        tool = "browser.play_result" if low.startswith("play") else "browser.open_video_result"
        return PlanStep(
            step_id=step_id,
            tool_id=tool,
            arguments={"index": idx},
            depends_on=depends_on,
            expected_outcome=f"Video result #{idx} is selected.",
            description=f"{'Play' if tool == 'browser.play_result' else 'Open'} video result #{idx}.",
        )

    # Play first / Nth video result
    play_match = re.match(
        r"^(?:play|open)\s+(?:the\s+)?(first|1st|second|2nd|third|3rd|video)\b.*$|^(?:pehla|first)\s+video\s+(?:chalao|play\s+karo)$",
        low,
    )
    if play_match:
        idx_word = (play_match.group(1) or "1").lower()
        idx = {"first": 1, "1st": 1, "video": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3}.get(idx_word, 1)
        return PlanStep(
            step_id=step_id,
            tool_id="browser.play_result",
            arguments={"index": idx},
            depends_on=depends_on,
            expected_outcome=f"Video result #{idx} is playing.",
            description=f"Play video result #{idx}.",
        )

    # Type text into active/known app
    type_match = re.match(r"^(?:type|write|likho)\s+(.+)$", clause.strip(), re.IGNORECASE)
    if type_match:
        payload = type_match.group(1).strip()
        if (payload.startswith('"') and payload.endswith('"')) or (payload.startswith("'") and payload.endswith("'")):
            payload = payload[1:-1]
        target = last_app or "notepad"
        if payload:
            return PlanStep(
                step_id=step_id,
                tool_id="text.type",
                arguments={"target": target, "text": payload},
                depends_on=depends_on,
                expected_outcome=f"Typed text into {target}.",
                description=f"Type text into {target}.",
            )

    # Open known app
    app_match = re.match(r"^(?:open|launch|start)\s+([a-z0-9 _.-]+)$|^([a-z0-9 _.-]+)\s+(?:kholo|chalao)$", low)
    if app_match:
        alias = (app_match.group(1) or app_match.group(2) or "").strip()
        if alias and alias not in {"it", "that", "something"}:
            return PlanStep(
                step_id=step_id,
                tool_id="apps.open",
                arguments={"alias": alias},
                depends_on=depends_on,
                expected_outcome=f"Application '{alias}' is open.",
                description=f"Open {alias}.",
            )

    # Volume set
    vol_match = re.match(r"^(?:set\s+volume\s+(?:to\s+)?|volume\s+)(\d{1,3})%?$", low)
    if vol_match:
        pct = max(0, min(100, int(vol_match.group(1))))
        return PlanStep(
            step_id=step_id,
            tool_id="audio.set_volume",
            arguments={"percent": pct},
            depends_on=depends_on,
            expected_outcome=f"System volume set to {pct}%.",
            description=f"Set volume to {pct}%.",
        )

    return None


def build_deterministic_plan(text: str) -> PlanProposal | None:
    """Build a deterministic single- or multi-step PlanProposal when rules match cleanly."""
    clauses, _ = _split_compound_clauses(text)
    if not clauses:
        return None
    steps: list[PlanStep] = []
    last_app = ""
    prev_id: str | None = None
    for idx, clause in enumerate(clauses):
        sid = f"s{idx + 1}"
        deps = (prev_id,) if prev_id is not None else ()
        step = _match_single_clause(clause, step_id=sid, depends_on=deps, last_app=last_app)
        if step is None:
            return None
        if step.tool_id == "apps.open":
            last_app = str(step.arguments.get("alias", ""))
        steps.append(step)
        prev_id = sid
    return PlanProposal(
        output_type=PlanOutputType.PLAN,
        goal=text.strip(),
        steps=tuple(steps),
        planner_source="deterministic",
        used_model=False,
    )


def build_compact_plan_catalog(tool_registry: ToolRegistry, *, max_tools: int = 16) -> list[dict[str, Any]]:
    """Build a compact, token-bounded tool summary strictly from ToolRegistry."""
    preferred_ids = (
        "apps.open",
        "windows.focus",
        "browser.launch",
        "browser.navigate",
        "browser.search_google",
        "browser.search_youtube",
        "browser.inspect_results",
        "browser.open_video_result",
        "browser.play_result",
        "browser.media_play",
        "browser.media_pause",
        "text.type",
        "files.find",
        "files.create_folder",
        "files.create_file",
        "audio.set_volume",
    )
    catalog: list[dict[str, Any]] = []
    for tid in preferred_ids:
        if len(catalog) >= max_tools:
            break
        td = tool_registry.get(tid)
        if td is None:
            continue
        catalog.append(
            {
                "tool_id": td.tool_id,
                "args": {
                    p.name: {
                        "type": p.schema.field_type,
                        "required": p.schema.required,
                    }
                    for p in td.input_schema.properties
                },
            }
        )
    return catalog


class LocalQwenPlannerAdapter:
    """Reuses LocalModelService to propose structured JSON multi-step plans."""

    def __init__(
        self,
        *,
        config: NikoConfig,
        tool_registry: ToolRegistry,
        validator: PlanValidator,
        model_service: Any = None,
    ) -> None:
        self._config = config
        self._registry = tool_registry
        self._validator = validator
        self._model_service = model_service

    def propose_plan(self, user_text: str, *, job_id: str, max_repairs: int = 1) -> PlanningResult:
        started = time.monotonic()
        if not self._config.ai.enabled or self._model_service is None:
            return PlanningResult(
                status="FALLBACK_REQUIRED",
                complexity=ComplexityClass.MULTI_STEP_REASONING,
                fallback_required=True,
                used_model=False,
                planner_source="qwen_unavailable",
                error_code="AI_MODEL_DISABLED",
                errors=("Local Qwen planner is disabled or unavailable; deterministic fast path remains active.",),
                elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
            )

        catalog = build_compact_plan_catalog(self._registry)
        system_prompt = (
            "You are Niko offline multi-step planner. Output ONLY one valid JSON object with keys: "
            "output_type ('plan'|'clarification'|'unsupported'), goal, steps (array of {step_id, tool_id, arguments, depends_on, expected_outcome}), "
            "clarification_question, unsupported_reason. Max 8 steps. Allowed tools: "
            + json.dumps(catalog, ensure_ascii=False)
        )
        prompt = f"User request: {user_text}"
        last_error = ""
        attempts = 0
        max_attempts = 1 + max(0, min(max_repairs, 1))

        while attempts < max_attempts:
            attempts += 1
            req_prompt = (
                f"{system_prompt}\n{prompt}"
                if not last_error
                else f"{system_prompt}\n{prompt}\nPrevious JSON error: {last_error}\nFix and output ONLY valid JSON."
            )
            req = InferenceRequest(
                request_id=f"plan_{uuid.uuid4().hex[:10]}",
                input_text=req_prompt,
                generation_mode=GenerationMode.INTENT_PREVIEW,
                maximum_output_tokens=min(384, self._config.ai.generation.max_output_tokens),
                temperature=0.0,
                top_p=1.0,
            )
            res = self._model_service.generate(req)
            if res.status != "OK":
                return PlanningResult(
                    status="FALLBACK_REQUIRED",
                    complexity=ComplexityClass.MULTI_STEP_REASONING,
                    fallback_required=True,
                    used_model=False,
                    planner_source="qwen_local",
                    error_code=res.error_code or "MODEL_INFERENCE_FAILED",
                    errors=(res.message or "Local model inference unavailable.",),
                    elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
                )

            try:
                raw_dict = parse_plan_json(res.generated_text)
                proposal = build_plan_proposal_from_dict(raw_dict, planner_source="qwen_local", used_model=True)
            except AgentError as exc:
                last_error = exc.message
                continue

            if proposal.output_type == PlanOutputType.CLARIFICATION:
                return PlanningResult(
                    status="CLARIFICATION_REQUIRED",
                    complexity=ComplexityClass.CLARIFICATION_REQUIRED,
                    proposal=proposal,
                    used_model=True,
                    planner_source="qwen_local",
                    clarification_question=proposal.clarification_question,
                    elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
                )
            if proposal.output_type == PlanOutputType.UNSUPPORTED:
                return PlanningResult(
                    status="UNSUPPORTED",
                    complexity=ComplexityClass.UNSUPPORTED_OR_BLOCKED,
                    proposal=proposal,
                    used_model=True,
                    planner_source="qwen_local",
                    unsupported_reason=proposal.unsupported_reason,
                    elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
                )

            val = self._validator.validate(proposal, job_id=job_id)
            if val.valid and val.validated_plan is not None:
                return PlanningResult(
                    status="READY",
                    complexity=ComplexityClass.MULTI_STEP_REASONING,
                    proposal=proposal,
                    validated_plan=val.validated_plan,
                    used_model=True,
                    planner_source="qwen_local",
                    elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
                )
            last_error = "; ".join(val.errors)

        return PlanningResult(
            status="FAILED",
            complexity=ComplexityClass.MULTI_STEP_REASONING,
            used_model=True,
            planner_source="qwen_local",
            error_code="PLAN_VALIDATION_FAILED",
            errors=(last_error or "Model failed to produce a valid plan.",),
            elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
        )


class MultiStepPlanner:
    """Rules-first multi-step planner combining deterministic and local Qwen planning."""

    def __init__(
        self,
        *,
        config: NikoConfig,
        tool_registry: ToolRegistry,
        model_service: Any = None,
    ) -> None:
        self._config = config
        self._registry = tool_registry
        self._validator = PlanValidator(
            tool_registry=tool_registry,
            max_steps=config.agent.planning.max_steps,
            default_step_timeout_seconds=float(config.agent.workflow.step_timeout_seconds),
        )
        self._qwen = LocalQwenPlannerAdapter(
            config=config,
            tool_registry=tool_registry,
            validator=self._validator,
            model_service=model_service,
        )

    @property
    def validator(self) -> PlanValidator:
        return self._validator

    def plan(self, user_text: str, *, job_id: str) -> PlanningResult:
        started = time.monotonic()
        complexity = classify_instruction_complexity(user_text)

        if complexity == ComplexityClass.UNSUPPORTED_OR_BLOCKED:
            return PlanningResult(
                status="UNSUPPORTED",
                complexity=complexity,
                unsupported_reason="Request blocked by safety policy (destructive or restricted operation).",
                error_code="UNSUPPORTED_OR_BLOCKED",
                elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
            )

        if complexity == ComplexityClass.CLARIFICATION_REQUIRED:
            return PlanningResult(
                status="CLARIFICATION_REQUIRED",
                complexity=complexity,
                clarification_question="Your request is ambiguous. Please specify which application, file, or target you mean.",
                error_code="CLARIFICATION_REQUIRED",
                elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
            )

        if complexity in {ComplexityClass.SINGLE_STEP, ComplexityClass.COMPOUND_DETERMINISTIC}:
            proposal = build_deterministic_plan(user_text)
            if proposal is not None:
                val = self._validator.validate(proposal, job_id=job_id)
                if val.valid and val.validated_plan is not None:
                    return PlanningResult(
                        status="READY",
                        complexity=complexity,
                        proposal=proposal,
                        validated_plan=val.validated_plan,
                        used_model=False,
                        planner_source="deterministic",
                        elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
                    )
                return PlanningResult(
                    status="FAILED",
                    complexity=complexity,
                    proposal=proposal,
                    used_model=False,
                    planner_source="deterministic",
                    error_code=val.error_code or "PLAN_VALIDATION_FAILED",
                    errors=val.errors,
                    elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
                )

        if not self._config.agent.planning.use_qwen_for_multi_step:
            return PlanningResult(
                status="FALLBACK_REQUIRED",
                complexity=ComplexityClass.MULTI_STEP_REASONING,
                fallback_required=True,
                used_model=False,
                planner_source="deterministic",
                error_code="QWEN_PLANNING_DISABLED",
                errors=("Qwen multi-step planning is disabled by configuration.",),
                elapsed_ms=round((time.monotonic() - started) * 1000.0, 2),
            )

        return self._qwen.propose_plan(
            user_text,
            job_id=job_id,
            max_repairs=self._config.agent.planning.max_model_repairs,
        )
