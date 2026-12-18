"""Exact WER, CER, critical-token accuracy, and clarification/negation metric calculators."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from typing import Any


def _edit_distance(seq_a: list[str] | str, seq_b: list[str] | str) -> int:
    la, lb = len(seq_a), len(seq_b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    prev = list(range(lb + 1))
    for i, ca in enumerate(seq_a, start=1):
        curr = [i] + [0] * lb
        for j, cb in enumerate(seq_b, start=1):
            cost = 0 if ca == cb else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[lb]


def normalize_eval_text(text: str) -> str:
    """Comparison-only case/punctuation normalization (never modifies stored raw outputs or queries)."""
    nfc = unicodedata.normalize("NFC", text or "").strip().lower()
    cleaned = re.sub(r"[.,!?;:\"'।॥()\[\]{}]+", " ", nfc)
    return " ".join(cleaned.split())


def compute_wer(reference: str, hypothesis: str) -> float:
    ref_words = normalize_eval_text(reference).split()
    hyp_words = normalize_eval_text(hypothesis).split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    return _edit_distance(ref_words, hyp_words) / float(len(ref_words))


def compute_cer(reference: str, hypothesis: str) -> float:
    ref_chars = normalize_eval_text(reference)
    hyp_chars = normalize_eval_text(hypothesis)
    if not ref_chars:
        return 0.0 if not hyp_chars else 1.0
    return _edit_distance(ref_chars, hyp_chars) / float(len(ref_chars))


@dataclass(frozen=True)
class FractionMetric:
    passed: int
    total: int

    @property
    def rate(self) -> float | None:
        if self.total <= 0:
            return None
        return round(self.passed / float(self.total), 4)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["rate"] = self.rate
        return d
