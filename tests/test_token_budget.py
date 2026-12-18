"""Unit tests for TokenBudgetManager conservative multi-script & exact /tokenize budget enforcement."""

from __future__ import annotations

import pytest

from jarvis_lite.brain.local_model.errors import CONTEXT_LIMIT_EXCEEDED, LocalModelError
from jarvis_lite.brain.local_model.token_budget import TokenBudgetManager


class _FakeClient:
    def __init__(self, tokens: list[int] | None = None, raise_err: bool = False) -> None:
        self._tokens = tokens
        self._raise = raise_err

    def tokenize(self, _text: str, timeout_seconds: float = 2.0):
        if self._raise:
            raise RuntimeError("tokenize error")
        return self._tokens


def test_token_budget_passes_when_within_context() -> None:
    mgr = TokenBudgetManager()
    chk = mgr.check_budget(
        messages=[{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hello JARVIS"}],
        reserved_output_tokens=64,
        effective_context_tokens=512,
    )
    assert chk.exact_tokenized is False
    assert chk.estimated_prompt_tokens > 0
    assert chk.reserved_output_tokens == 64


def test_token_budget_uses_client_tokenize_when_available() -> None:
    mgr = TokenBudgetManager()
    chk = mgr.check_budget(
        messages=[{"role": "user", "content": "test"}],
        reserved_output_tokens=32,
        effective_context_tokens=512,
        client=_FakeClient(tokens=[1, 2, 3, 4, 5]),  # type: ignore[arg-type]
    )
    assert chk.exact_tokenized is True
    assert chk.estimated_prompt_tokens == 48 + 5


def test_token_budget_rejects_oversized_prompt_without_truncation() -> None:
    mgr = TokenBudgetManager()
    long_text = "word " * 500
    with pytest.raises(LocalModelError) as exc_info:
        mgr.check_budget(
            messages=[{"role": "user", "content": long_text}],
            reserved_output_tokens=128,
            effective_context_tokens=512,
        )
    assert exc_info.value.error_code == CONTEXT_LIMIT_EXCEEDED


def test_token_budget_accounts_for_devanagari_multibyte_weight() -> None:
    mgr = TokenBudgetManager()
    hindi = "विंडोज़ कंप्यूटर असिस्टेंट " * 10
    ascii_text = "abc " * 10
    assert mgr.estimate_tokens_conservative(hindi) > mgr.estimate_tokens_conservative(ascii_text)
