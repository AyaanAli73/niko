"""JSONL corpus loaders for Part 7.5 TTS listening, pronunciation, and semantic suites."""

from __future__ import annotations

import json
from pathlib import Path

from jarvis_lite.voice.evaluation.tts_models import ListeningCase


def load_tts_jsonl_corpus(path: Path) -> list[ListeningCase]:
    p = Path(path)
    if not p.is_file():
        return []
    cases: list[ListeningCase] = []
    for raw_line in p.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        obj = json.loads(line)
        cases.append(
            ListeningCase(
                case_id=str(obj["case_id"]),
                source_text=str(obj["source_text"]),
                locale=str(obj.get("locale", "en")),
                response_kind=str(obj.get("response_kind", "VERIFIED_SUCCESS")),
                expected_semantic_facts=tuple(str(x) for x in obj.get("expected_semantic_facts", [])),
                expected_pronunciation_targets=tuple(str(x) for x in obj.get("expected_pronunciation_targets", [])),
                permitted_pronunciation_variants=tuple(str(x) for x in obj.get("permitted_pronunciation_variants", [])),
                prohibited_claims=tuple(str(x) for x in obj.get("prohibited_claims", [])),
                difficulty=str(obj.get("difficulty", "standard")),
                privacy_classification=str(obj.get("privacy_classification", "CLEAR")),
                evaluation_split=str(obj.get("evaluation_split", "eval")),
            )
        )
    return cases
