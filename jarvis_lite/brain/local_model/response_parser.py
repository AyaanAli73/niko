"""Untrusted response parser for local OpenAI-compatible llama.cpp completions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from jarvis_lite.brain.local_model.errors import MODEL_RESPONSE_INVALID, LocalModelError


@dataclass(frozen=True)
class ParsedCompletion:
    generated_text: str
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    truncated: bool
    tokens_per_second: float | None


def parse_chat_completion_response(
    payload: dict[str, Any],
    *,
    inference_duration_ms: float,
) -> ParsedCompletion:
    """Validate and extract text + metrics from local llama-server response without executing text."""
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LocalModelError("Local model response contained no completion choices.", MODEL_RESPONSE_INVALID)

    first = choices[0]
    if not isinstance(first, dict):
        raise LocalModelError("Invalid completion choice entry.", MODEL_RESPONSE_INVALID)

    msg = first.get("message")
    if isinstance(msg, dict) and msg.get("tool_calls"):
        raise LocalModelError(
            "Local model native tool_calls payload is forbidden in preview-only mode.",
            MODEL_RESPONSE_INVALID,
        )
    if isinstance(msg, dict) and isinstance(msg.get("content"), str):
        text = msg["content"]
    elif isinstance(first.get("text"), str):
        text = first["text"]
    else:
        raise LocalModelError("Local model response missing completion text.", MODEL_RESPONSE_INVALID)

    if not text.strip():
        raise LocalModelError("Local model returned empty completion text.", MODEL_RESPONSE_INVALID)

    finish = first.get("finish_reason")
    finish_str = str(finish) if finish is not None else None
    truncated = finish_str == "length"

    prompt_toks: int | None = None
    comp_toks: int | None = None
    usage = payload.get("usage")
    if isinstance(usage, dict):
        pt = usage.get("prompt_tokens")
        ct = usage.get("completion_tokens")
        if isinstance(pt, int) and not isinstance(pt, bool) and pt >= 0:
            prompt_toks = pt
        if isinstance(ct, int) and not isinstance(ct, bool) and ct >= 0:
            comp_toks = ct

    tps: float | None = None
    timings = payload.get("timings")
    if isinstance(timings, dict) and isinstance(timings.get("predicted_per_second"), (int, float)):
        tps = round(float(timings["predicted_per_second"]), 2)
    elif comp_toks is not None and inference_duration_ms > 0:
        tps = round(comp_toks / (inference_duration_ms / 1000.0), 2)

    return ParsedCompletion(
        generated_text=text.strip(),
        finish_reason=finish_str,
        prompt_tokens=prompt_toks,
        completion_tokens=comp_toks,
        truncated=truncated,
        tokens_per_second=tps,
    )
