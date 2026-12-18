"""Token budget verification accounting for multi-script UTF-8 and reserved output headroom."""

from __future__ import annotations

import math
from dataclasses import dataclass

from jarvis_lite.brain.local_model.errors import CONTEXT_LIMIT_EXCEEDED, LocalModelError
from jarvis_lite.brain.local_model.local_client import LocalInferenceClient

_CHAT_TEMPLATE_OVERHEAD_TOKENS = 48
_SAFETY_MARGIN_TOKENS = 32


@dataclass(frozen=True)
class TokenBudgetCheck:
    estimated_prompt_tokens: int
    reserved_output_tokens: int
    effective_context_tokens: int
    safety_margin_tokens: int
    exact_tokenized: bool


class TokenBudgetManager:
    """Checks prompt + reserved output + overhead against effective_context_tokens without truncation."""

    def estimate_tokens_conservative(self, text: str) -> int:
        if not text:
            return 0
        # Hindi/Devanagari & non-ASCII UTF-8 scripts often encode at ~1.5-2 tokens per word or ~2 bytes/token
        ascii_chars = sum(1 for ch in text if ord(ch) < 128)
        non_ascii_chars = len(text) - ascii_chars
        est_ascii = math.ceil(ascii_chars / 3.5)
        est_non_ascii = math.ceil(non_ascii_chars / 1.3)
        return max(1, est_ascii + est_non_ascii)

    def check_budget(
        self,
        *,
        messages: list[dict[str, str]],
        reserved_output_tokens: int,
        effective_context_tokens: int,
        client: LocalInferenceClient | None = None,
    ) -> TokenBudgetCheck:
        exact = False
        prompt_tokens = _CHAT_TEMPLATE_OVERHEAD_TOKENS
        joined = "\n".join(m.get("content", "") for m in messages)

        if client is not None:
            try:
                toks = client.tokenize(joined, timeout_seconds=2.0)
                if toks is not None:
                    prompt_tokens += len(toks)
                    exact = True
            except Exception:  # noqa: BLE001
                exact = False

        if not exact:
            prompt_tokens += self.estimate_tokens_conservative(joined)

        total_needed = prompt_tokens + reserved_output_tokens + _SAFETY_MARGIN_TOKENS
        if total_needed > effective_context_tokens:
            raise LocalModelError(
                f"Prompt + reserved output ({total_needed} tokens) exceeds effective context ({effective_context_tokens} tokens). Please shorten the prompt.",
                CONTEXT_LIMIT_EXCEEDED,
            )

        return TokenBudgetCheck(
            estimated_prompt_tokens=prompt_tokens,
            reserved_output_tokens=reserved_output_tokens,
            effective_context_tokens=effective_context_tokens,
            safety_margin_tokens=_SAFETY_MARGIN_TOKENS,
            exact_tokenized=exact,
        )
