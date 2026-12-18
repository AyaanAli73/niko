"""Tests for StructuredGenerator (constrained format, truncation rejection, single retry, cancellation)."""

from __future__ import annotations

import threading

from jarvis_lite.brain.local_model.models import InferenceResult
from jarvis_lite.brain.planning.errors import AI_EXECUTION_CANCELLED, AI_RESPONSE_TRUNCATED
from jarvis_lite.brain.planning.strict_json import parse_strict_json
from jarvis_lite.brain.planning.structured_generation import StructuredGenerator


class _FakeModelSvc:
    def __init__(self, responses: list[InferenceResult]) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []

    def generate_structured(self, **kwargs):
        self.calls.append(kwargs)
        return self._responses.pop(0)


def _ok_check(raw: str):
    try:
        parse_strict_json(raw)
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def test_structured_generator_passes_json_schema_and_retries_once_on_syntax_failure() -> None:
    svc = _FakeModelSvc(
        [
            InferenceResult(
                request_id="r1-att1",
                model_id="qwen",
                runtime_id="llama_cpp",
                status="OK",
                generated_text="{bad json",
                finish_reason="stop",
            ),
            InferenceResult(
                request_id="r1-att2",
                model_id="qwen",
                runtime_id="llama_cpp",
                status="OK",
                generated_text='{"schema_version":1,"kind":"answer","text":"ok"}',
                finish_reason="stop",
                prompt_tokens=80,
                completion_tokens=12,
            ),
        ]
    )
    gen = StructuredGenerator()
    rep = gen.generate_proposal_text(
        model_service=svc,  # type: ignore[arg-type]
        request_id="r1",
        build_prompt_fn=lambda hint: [{"role": "user", "content": hint or "hi"}],
        candidate_tool_ids=("apps.open",),
        parse_and_schema_fn=_ok_check,
        max_attempts=2,
    )
    assert rep.ok is True
    assert rep.attempts_used == 2
    assert svc.calls[0]["response_format"]["type"] == "json_schema"
    assert svc.calls[0]["temperature"] == 0.0


def test_structured_generator_rejects_truncated_finish_reason_length() -> None:
    svc = _FakeModelSvc(
        [
            InferenceResult(
                request_id="r2-att1",
                model_id="qwen",
                runtime_id="llama_cpp",
                status="OK",
                generated_text='{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"notepad"}}',
                finish_reason="length",
                truncated=True,
            ),
        ]
    )
    gen = StructuredGenerator()
    rep = gen.generate_proposal_text(
        model_service=svc,  # type: ignore[arg-type]
        request_id="r2",
        build_prompt_fn=lambda _h: [{"role": "user", "content": "hi"}],
        candidate_tool_ids=("apps.open",),
        parse_and_schema_fn=_ok_check,
        max_attempts=1,
    )
    assert rep.ok is False
    assert rep.truncated is True
    assert rep.error_code == AI_RESPONSE_TRUNCATED


def test_structured_generator_honors_pre_cancellation() -> None:
    svc = _FakeModelSvc([])
    ev = threading.Event()
    ev.set()
    rep = StructuredGenerator().generate_proposal_text(
        model_service=svc,  # type: ignore[arg-type]
        request_id="r3",
        build_prompt_fn=lambda _h: [{"role": "user", "content": "hi"}],
        candidate_tool_ids=("apps.open",),
        parse_and_schema_fn=_ok_check,
        cancellation_token=ev,
    )
    assert rep.ok is False
    assert rep.error_code == AI_EXECUTION_CANCELLED
    assert len(svc.calls) == 0
