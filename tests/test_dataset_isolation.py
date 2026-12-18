"""Tests enforcing holdout dataset split isolation and zero leakage into prompts/rules."""

from __future__ import annotations

from jarvis_lite.brain.evaluation.corpus_loader import load_split_corpus
from jarvis_lite.brain.evaluation.corpus_validator import validate_single_turn_corpus
from jarvis_lite.brain.evaluation.dataset_split import verify_split_isolation
from jarvis_lite.config.paths import resolve_project_root


def test_holdout_split_is_isolated_from_dev_val_and_prompts() -> None:
    root = resolve_project_root()
    recs, _ = load_split_corpus(root)
    res = verify_split_isolation(recs)
    assert res["isolated"] is True, res["errors"]
    assert res["split_sizes"]["holdout"] >= 80
    assert res["split_sizes"]["development"] >= 250
    assert res["split_sizes"]["validation"] >= 80


def test_all_corpus_records_prohibit_automatic_execution() -> None:
    root = resolve_project_root()
    recs, _ = load_split_corpus(root)
    assert all(not r.allow_execution for r in recs)
    val = validate_single_turn_corpus(recs)
    assert val["valid"] is True
