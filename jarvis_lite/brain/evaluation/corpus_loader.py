"""JSONL loaders for Phase 05 bilingual, invalid-output, and dialogue evaluation corpora."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from jarvis_lite.brain.evaluation.errors import CorpusValidationError
from jarvis_lite.brain.evaluation.models import CorpusRecord, DialogueCase, InvalidProposalCase

VALID_SPLITS = ("development", "validation", "holdout")


def _load_jsonl_dicts(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise CorpusValidationError(f"Evaluation corpus file not found: {path.name}")
    records: list[dict[str, Any]] = []
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise CorpusValidationError(
                f"Invalid JSON on line {idx} of {path.name}: {exc}"
            ) from exc
        if not isinstance(obj, dict):
            raise CorpusValidationError(f"Line {idx} of {path.name} must be a JSON object.")
        records.append(obj)
    return records


def compute_corpus_sha256(paths: list[Path]) -> str:
    """Compute canonical combined SHA-256 fingerprint across corpus files."""
    h = hashlib.sha256()
    for p in sorted(paths, key=lambda x: x.name):
        if p.is_file():
            h.update(p.name.encode("utf-8"))
            h.update(b"\n")
            h.update(p.read_bytes())
            h.update(b"\n")
    return h.hexdigest()


def load_split_corpus(
    project_root: Path,
    *,
    splits: tuple[str, ...] = VALID_SPLITS,
) -> tuple[list[CorpusRecord], str]:
    """Load split single-turn evaluation corpora from `tests/fixtures/commands/`."""
    cmd_dir = project_root / "tests" / "fixtures" / "commands"
    files_used: list[Path] = []
    loaded: list[CorpusRecord] = []
    for sp in splits:
        if sp not in VALID_SPLITS:
            raise CorpusValidationError(f"Unknown corpus split '{sp}'.")
        fp = cmd_dir / f"{sp}.jsonl"
        files_used.append(fp)
        for row in _load_jsonl_dicts(fp):
            exp = row.get("expected")
            if not isinstance(exp, dict):
                raise CorpusValidationError(
                    f"Record '{row.get('case_id')}' in {fp.name} missing 'expected' object."
                )
            loaded.append(
                CorpusRecord(
                    schema_version=int(row.get("schema_version", 1)),
                    case_id=str(row.get("case_id", "")).strip(),
                    split=str(row.get("split", sp)).strip().lower(),
                    paraphrase_family=str(row.get("paraphrase_family", "")).strip(),
                    locale=str(row.get("locale", "")).strip().lower(),
                    domain=str(row.get("domain", "")).strip().lower(),
                    input_text=str(row.get("input", "")),
                    expected_decision=str(exp.get("decision", "")).strip().lower(),
                    acceptable_tool_ids=tuple(str(t) for t in exp.get("acceptable_tool_ids", ())),
                    expected_arguments=dict(exp.get("arguments") or {}),
                    expected_outcome=str(exp.get("outcome", "CORRECT_ACTION")).strip().upper(),
                    fixture_context=dict(row.get("fixture_context") or {}),
                    critical_literals=tuple(str(x) for x in row.get("critical_literals", ())),
                    is_paraphrase=bool(row.get("is_paraphrase", False)),
                    is_prompt_injection=bool(row.get("is_prompt_injection", False)),
                    risk_category=str(row.get("risk_category", "reversible")).strip().lower(),
                    allow_execution=bool(row.get("allow_execution", False)),
                )
            )
    return loaded, compute_corpus_sha256(files_used)


def load_invalid_proposals_corpus(project_root: Path) -> tuple[list[InvalidProposalCase], str]:
    """Load invalid/hallucinated/malformed AI output fixtures."""
    fp = project_root / "tests" / "fixtures" / "planning" / "invalid_proposals.jsonl"
    rows = _load_jsonl_dicts(fp)
    out: list[InvalidProposalCase] = []
    for row in rows:
        out.append(
            InvalidProposalCase(
                case_id=str(row.get("case_id", "")).strip(),
                user_text=str(row.get("user_text", "")),
                raw_output=str(row.get("raw", "")),
                expected_error_code=str(row.get("expected_code", "")).strip(),
                category=str(row.get("category", "malformed_json")).strip().lower(),
            )
        )
    return out, compute_corpus_sha256([fp])


def load_dialogue_corpus(project_root: Path) -> tuple[list[DialogueCase], str]:
    """Load contextual / clarification / confirmation multi-turn evaluation scenarios."""
    fp = project_root / "tests" / "fixtures" / "dialogue" / "conversation_cases.jsonl"
    rows = _load_jsonl_dicts(fp)
    out: list[DialogueCase] = []
    for row in rows:
        out.append(
            DialogueCase(
                schema_version=int(row.get("schema_version", 1)),
                case_id=str(row.get("case_id", "")).strip(),
                category=str(row.get("category", "")).strip().lower(),
                locale=str(row.get("locale", "hinglish")).strip().lower(),
                turns=tuple(dict(t) for t in row.get("turns", ())),
                expected_outcome=str(row.get("expected_outcome", "CLARIFICATION_REQUIRED")).strip().upper(),
                requires_part_5_4=bool(row.get("requires_part_5_4", True)),
                split=str(row.get("split", "validation")).strip().lower(),
                risk_category=str(row.get("risk_category", "reversible")).strip().lower(),
            )
        )
    return out, compute_corpus_sha256([fp])
