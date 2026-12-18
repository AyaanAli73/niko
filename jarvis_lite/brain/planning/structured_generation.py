"""Schema-constrained local generation adapter and runtime capability probe."""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from jarvis_lite.brain.local_model.models import InferenceResult
from jarvis_lite.brain.planning.action_schema import (
    StructuredGenerationReport,
    build_proposal_json_schema,
)
from jarvis_lite.brain.planning.errors import (
    AI_EXECUTION_CANCELLED,
    AI_PLANNER_DISABLED,
    AI_RESPONSE_TRUNCATED,
    AI_STRUCTURED_GENERATION_UNAVAILABLE,
)


@dataclass(frozen=True)
class CapabilityProbeCheck:
    probe_id: str
    passed: bool
    finish_reason: str | None = None
    details: str = ""
    latency_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ConstrainedCapabilityReport:
    structured_generation_supported: bool
    supported_format: str
    runtime_version: str
    schema_probe_passed: bool
    checks: tuple[CapabilityProbeCheck, ...] = ()
    known_limitations: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "structured_generation_supported": self.structured_generation_supported,
            "supported_format": self.supported_format,
            "runtime_version": self.runtime_version,
            "schema_probe_passed": self.schema_probe_passed,
            "checks": [c.to_dict() for c in self.checks],
            "known_limitations": list(self.known_limitations),
        }


def probe_structured_generation(
    model_service: Any,
    *,
    runtime_version: str = "b13171",
) -> ConstrainedCapabilityReport:
    """Execute harmless schema-constrained probes against the live llama.cpp service."""
    checks: list[CapabilityProbeCheck] = []
    limitations: list[str] = []

    if model_service is None:
        return ConstrainedCapabilityReport(
            structured_generation_supported=False,
            supported_format="none",
            runtime_version=runtime_version,
            schema_probe_passed=False,
            known_limitations=("No LocalModelService available.",),
        )

    probe_specs: tuple[tuple[str, str, dict[str, Any], int, Callable[[dict[str, Any], InferenceResult], bool]], ...] = (
        (
            "01_simple_json_object",
            'Return {"status": "ok"}',
            {
                "type": "object",
                "properties": {"status": {"type": "string"}},
                "required": ["status"],
                "additionalProperties": False,
            },
            32,
            lambda obj, res: res.status == "OK" and isinstance(obj.get("status"), str),
        ),
        (
            "02_bounded_enum",
            'Choose kind="answer" only.',
            {
                "type": "object",
                "properties": {"kind": {"type": "string", "enum": ["action", "answer"]}},
                "required": ["kind"],
                "additionalProperties": False,
            },
            32,
            lambda obj, res: res.status == "OK" and obj.get("kind") in {"action", "answer"},
        ),
        (
            "03_required_argument_field",
            'Reply JSON setting volume to 40: {"percent": 40}',
            {
                "type": "object",
                "properties": {"percent": {"type": "integer"}},
                "required": ["percent"],
                "additionalProperties": False,
            },
            32,
            lambda obj, res: res.status == "OK" and isinstance(obj.get("percent"), int) and not isinstance(obj.get("percent"), bool),
        ),
        (
            "04_ai_proposal_envelope",
            'Answer briefly: Python is a language. Return kind="answer".',
            build_proposal_json_schema(("apps.open", "audio.set_volume")),
            96,
            lambda obj, res: res.status == "OK" and obj.get("schema_version") == 1 and obj.get("kind") in {"action", "clarification", "answer", "unsupported"},
        ),
        (
            "05_candidate_tool_schema",
            'User wants to open calculator. Return kind="action", tool_id="apps.open", arguments={"alias":"calculator"}.',
            build_proposal_json_schema(("apps.open", "audio.get_volume")),
            96,
            lambda obj, res: res.status == "OK" and (obj.get("tool_id") is None or obj.get("tool_id") in {"apps.open", "audio.get_volume"}),
        ),
        (
            "06_unicode_literal",
            'User asked: "पाइथन क्या है?" Answer in Hindi.',
            build_proposal_json_schema(("apps.open",)),
            96,
            lambda obj, res: res.status == "OK" and isinstance(obj, dict),
        ),
        (
            "07_truncation_detection",
            "Write a long detailed explanation of Windows memory.",
            build_proposal_json_schema(("apps.open",)),
            8,
            lambda _obj, res: res.status == "OK" and (res.finish_reason == "length" or res.truncated or res.completion_tokens == 8),
        ),
    )

    for pid, u_msg, schema, max_tok, checker in probe_specs:
        t0 = time.perf_counter()
        res = model_service.generate_structured(
            request_id=f"probe-{pid}-{uuid.uuid4().hex[:6]}",
            messages=[
                {"role": "system", "content": "Return one JSON object strictly matching the supplied JSON Schema."},
                {"role": "user", "content": u_msg},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {"strict": True, "schema": schema},
            },
            max_output_tokens=max_tok,
            temperature=0.0,
            top_p=1.0,
            seed=42,
            allow_when_disabled=True,
        )
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        parsed_obj: dict[str, Any] = {}
        ok = False
        details = res.message
        if res.status == "OK":
            try:
                loaded = json.loads(res.generated_text)
                if isinstance(loaded, dict):
                    parsed_obj = loaded
                ok = bool(checker(parsed_obj, res))
                details = f"finish_reason={res.finish_reason}, tokens={res.completion_tokens}"
            except Exception as exc:  # noqa: BLE001
                ok = pid == "07_truncation_detection" and bool(res.truncated or res.finish_reason == "length")
                details = f"parse_note={exc}; finish_reason={res.finish_reason}"
        checks.append(
            CapabilityProbeCheck(
                probe_id=pid,
                passed=ok,
                finish_reason=res.finish_reason,
                details=details,
                latency_ms=ms,
            )
        )

    core_passed = all(c.passed for c in checks[:6])
    trunc_passed = checks[6].passed if len(checks) >= 7 else False
    if not trunc_passed:
        limitations.append("Tight 8-token cap completed before length truncation or returned short JSON.")
    limitations.append(
        "json_schema constraints enforce JSON syntax/enum keys only; Qwen2.5-0.5B semantic intent/arguments require independent Python validation."
    )
    return ConstrainedCapabilityReport(
        structured_generation_supported=core_passed,
        supported_format="response_format.json_schema (strict=True)" if core_passed else "none",
        runtime_version=runtime_version,
        schema_probe_passed=core_passed and trunc_passed,
        checks=tuple(checks),
        known_limitations=tuple(limitations),
    )


class StructuredGenerator:
    """Runs bounded schema-constrained generation with at most 1 pre-execution syntax retry."""

    def generate_proposal_text(
        self,
        *,
        model_service: Any,
        request_id: str,
        build_prompt_fn: Callable[[str | None], list[dict[str, str]]],
        candidate_tool_ids: tuple[str, ...],
        parse_and_schema_fn: Callable[[str], tuple[bool, str | None]],
        max_output_tokens: int = 128,
        max_attempts: int = 2,
        structured_generation: bool = True,
        require_constrained: bool = True,
        deadline: float | None = None,
        cancellation_token: threading.Event | None = None,
    ) -> StructuredGenerationReport:
        if model_service is None or not hasattr(model_service, "generate_structured"):
            return StructuredGenerationReport(
                ok=False,
                error_code=AI_STRUCTURED_GENERATION_UNAVAILABLE,
                message="Local model structured generation runtime is unavailable.",
            )

        if not structured_generation and require_constrained:
            return StructuredGenerationReport(
                ok=False,
                error_code=AI_STRUCTURED_GENERATION_UNAVAILABLE,
                message="Constrained generation is required by policy before proposal execution.",
            )

        schema_dict = build_proposal_json_schema(candidate_tool_ids)
        response_format = (
            {
                "type": "json_schema",
                "json_schema": {"strict": True, "schema": schema_dict},
            }
            if structured_generation
            else None
        )

        capped_attempts = max(1, min(int(max_attempts), 2))
        retry_hint: str | None = None
        last_res: InferenceResult | None = None

        for attempt in range(1, capped_attempts + 1):
            if cancellation_token is not None and cancellation_token.is_set():
                return StructuredGenerationReport(
                    ok=False,
                    attempts_used=attempt - 1,
                    error_code=AI_EXECUTION_CANCELLED,
                    message="Structured generation cancelled.",
                )

            messages = build_prompt_fn(retry_hint)
            inf = model_service.generate_structured(
                request_id=f"{request_id}-att{attempt}",
                messages=messages,
                response_format=response_format,
                max_output_tokens=max_output_tokens,
                temperature=0.0,
                top_p=1.0,
                seed=42,
                deadline=deadline,
                cancellation_token=cancellation_token,
                allow_when_disabled=False,
            )
            last_res = inf

            if inf.status == "CANCELLED":
                return StructuredGenerationReport(
                    ok=False,
                    attempts_used=attempt,
                    inference_duration_ms=inf.inference_duration_ms,
                    error_code=AI_EXECUTION_CANCELLED,
                    message=inf.message,
                )
            if inf.status == "DISABLED":
                return StructuredGenerationReport(
                    ok=False,
                    attempts_used=attempt,
                    error_code=AI_PLANNER_DISABLED,
                    message=inf.message,
                )
            if inf.status != "OK":
                return StructuredGenerationReport(
                    ok=False,
                    attempts_used=attempt,
                    inference_duration_ms=inf.inference_duration_ms,
                    error_code=inf.error_code or AI_STRUCTURED_GENERATION_UNAVAILABLE,
                    message=inf.message,
                )

            if inf.truncated or inf.finish_reason == "length":
                retry_hint = "truncated at max_output_tokens; output a shorter JSON object"
                if attempt == capped_attempts:
                    return StructuredGenerationReport(
                        ok=False,
                        raw_text=inf.generated_text,
                        finish_reason=inf.finish_reason,
                        attempts_used=attempt,
                        prompt_tokens=inf.prompt_tokens,
                        completion_tokens=inf.completion_tokens,
                        inference_duration_ms=inf.inference_duration_ms,
                        server_rss_mb=inf.resource_observations.get("rss_mb"),
                        truncated=True,
                        error_code=AI_RESPONSE_TRUNCATED,
                        message="Structured response hit token limit (truncated) and was rejected.",
                    )
                continue

            if inf.finish_reason not in {None, "stop"}:
                return StructuredGenerationReport(
                    ok=False,
                    raw_text=inf.generated_text,
                    finish_reason=inf.finish_reason,
                    attempts_used=attempt,
                    inference_duration_ms=inf.inference_duration_ms,
                    error_code=AI_RESPONSE_TRUNCATED,
                    message=f"Unsupported completion finish_reason '{inf.finish_reason}'.",
                )

            valid_syntax, syntax_err = parse_and_schema_fn(inf.generated_text)
            if valid_syntax:
                return StructuredGenerationReport(
                    ok=True,
                    raw_text=inf.generated_text,
                    finish_reason=inf.finish_reason,
                    attempts_used=attempt,
                    prompt_tokens=inf.prompt_tokens,
                    completion_tokens=inf.completion_tokens,
                    inference_duration_ms=inf.inference_duration_ms,
                    server_rss_mb=inf.resource_observations.get("rss_mb"),
                    truncated=False,
                )
            retry_hint = syntax_err or "invalid JSON or schema fields"

        return StructuredGenerationReport(
            ok=False,
            raw_text=last_res.generated_text if last_res else "",
            finish_reason=last_res.finish_reason if last_res else None,
            attempts_used=capped_attempts,
            inference_duration_ms=last_res.inference_duration_ms if last_res else 0.0,
            error_code="AI_JSON_INVALID",
            message=f"Structured generation failed validation after {capped_attempts} attempts: {retry_hint}",
        )
