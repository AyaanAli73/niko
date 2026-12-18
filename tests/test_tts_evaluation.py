"""Tests for Part 7.5 60+ case listening, pronunciation, and semantic integrity corpora."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.voice.evaluation.pronunciation_evaluator import evaluate_pronunciation_case
from jarvis_lite.voice.evaluation.semantic_evaluator import evaluate_semantic_case
from jarvis_lite.voice.evaluation.tts_corpus_loader import load_tts_jsonl_corpus
from jarvis_lite.voice.normalizer import SpeechNormalizer


def test_listening_corpus_has_60_cases_and_preserves_semantics() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load().config
    norm = SpeechNormalizer(config=cfg, project_root=root)

    listening = load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "listening_corpus.jsonl")
    assert len(listening) >= 60
    assert sum(1 for c in listening if c.locale == "en") >= 20
    assert sum(1 for c in listening if c.locale == "hi") >= 20
    assert sum(1 for c in listening if c.locale == "hinglish") >= 20

    sem_cases = load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "semantic_integrity_cases.jsonl")
    assert len(sem_cases) >= 10
    failures = [evaluate_semantic_case(c, normalizer=norm) for c in (listening + sem_cases)]
    bad = [r for r in failures if not r.passed]
    assert bad == [], f"Semantic integrity failures: {bad}"


def test_pronunciation_corpus_preserves_brand_and_tech_terms() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load().config
    norm = SpeechNormalizer(config=cfg, project_root=root)

    pron_cases = load_tts_jsonl_corpus(root / "tests" / "fixtures" / "speech" / "pronunciation_corpus.jsonl")
    assert len(pron_cases) >= 27
    results = [evaluate_pronunciation_case(c, normalizer=norm) for c in pron_cases]
    bad = [r for r in results if not r.passed]
    assert bad == [], f"Pronunciation failures: {bad}"
