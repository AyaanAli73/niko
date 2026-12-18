"""Corpus loader for Part 6.5 quiet/noisy multilingual voice evaluation and synthetic fixtures."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Canonical 10-command original checkpoint corpus (quiet & noisy room evaluation).
CANONICAL_PHASE_06_TEN_COMMANDS: tuple[dict[str, Any], ...] = (
    {
        "id": "ckpt_01",
        "text": "Open Chrome.",
        "expected_intent": "apps.open",
        "expected_tool": "apps.open",
        "expected_args": {"alias": "google_chrome"},
        "language_group": "en",
        "vosk_hi_applicable": False,
        "vosk_en_applicable": True,
        "critical_tokens": ["google_chrome"],
    },
    {
        "id": "ckpt_02",
        "text": "Jarvis, browser khol do.",
        "expected_intent": "apps.open",
        "expected_tool": "apps.open",
        "expected_args": {"alias": "google_chrome"},
        "language_group": "hinglish",
        "vosk_hi_applicable": False,
        "vosk_en_applicable": False,
        "critical_tokens": ["browser", "google_chrome"],
    },
    {
        "id": "ckpt_03",
        "text": "Volume chalis kar do.",
        "expected_intent": "audio.set_volume",
        "expected_tool": "audio.set_volume",
        "expected_args": {"percent": 40},
        "language_group": "hinglish",
        "vosk_hi_applicable": True,
        "vosk_en_applicable": False,
        "critical_tokens": ["40"],
    },
    {
        "id": "ckpt_04",
        "text": "Volume pachas kar do.",
        "expected_intent": "audio.set_volume",
        "expected_tool": "audio.set_volume",
        "expected_args": {"percent": 50},
        "language_group": "hinglish",
        "vosk_hi_applicable": True,
        "vosk_en_applicable": False,
        "critical_tokens": ["50"],
    },
    {
        "id": "ckpt_05",
        "text": "Chrome mat kholo.",
        "expected_intent": "NEGATED",
        "expected_tool": None,
        "expected_args": {},
        "language_group": "hinglish",
        "vosk_hi_applicable": False,
        "vosk_en_applicable": False,
        "critical_tokens": ["NEGATION", "google_chrome"],
        "is_negated": True,
    },
    {
        "id": "ckpt_06",
        "text": "YouTube par Blender animation tutorial search karo.",
        "expected_intent": "browser.search_youtube",
        "expected_tool": "browser.search_youtube",
        "expected_args": {"query": "Blender animation tutorial"},
        "language_group": "hinglish",
        "vosk_hi_applicable": False,
        "vosk_en_applicable": False,
        "critical_tokens": ["youtube", "Blender animation tutorial"],
    },
    {
        "id": "ckpt_07",
        "text": "Search YouTube for C++ tutorials.",
        "expected_intent": "browser.search_youtube",
        "expected_tool": "browser.search_youtube",
        "expected_args": {"query": "C++ tutorials"},
        "language_group": "en",
        "vosk_hi_applicable": False,
        "vosk_en_applicable": True,
        "critical_tokens": ["youtube", "C++ tutorials"],
    },
    {
        "id": "ckpt_08",
        "text": "Downloads mein PDF files dhundo.",
        "expected_intent": "files.find",
        "expected_tool": "files.find",
        "expected_args": {"root": "downloads", "extensions": [".pdf"]},
        "language_group": "hinglish",
        "vosk_hi_applicable": False,
        "vosk_en_applicable": False,
        "critical_tokens": ["downloads", "pdf"],
    },
    {
        "id": "ckpt_09",
        "text": "Notepad mein Hello World likho.",
        "expected_intent": "text.type",
        "expected_tool": "text.type",
        "expected_args": {"target": "notepad", "text": "Hello World"},
        "language_group": "hinglish",
        "vosk_hi_applicable": False,
        "vosk_en_applicable": False,
        "critical_tokens": ["notepad", "Hello World"],
    },
    {
        "id": "ckpt_10",
        "text": "जार्विस, क्रोम खोलो।",
        "expected_intent": "apps.open",
        "expected_tool": "apps.open",
        "expected_args": {"alias": "google_chrome"},
        "language_group": "hi",
        "vosk_hi_applicable": True,
        "vosk_en_applicable": False,
        "critical_tokens": ["google_chrome"],
    },
)


@dataclass(frozen=True)
class RecordedEvaluationSample:
    sample_id: str
    environment: str  # quiet | noisy
    expected_transcript: str
    expected_tool: str | None
    expected_args: dict[str, Any]
    wav_path: str
    language_group: str = "hinglish"
    is_negated: bool = False
    requires_clarification: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_jsonl_cases(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def load_recorded_audio_eval_manifest(manifest_path: Path) -> list[RecordedEvaluationSample]:
    """Load optional user-recorded quiet/noisy WAV evaluation pairs without inventing samples."""
    if not manifest_path.is_file():
        return []
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    out: list[RecordedEvaluationSample] = []
    for item in raw.get("samples", []):
        out.append(
            RecordedEvaluationSample(
                sample_id=str(item["sample_id"]),
                environment=str(item.get("environment", "quiet")).lower(),
                expected_transcript=str(item["expected_transcript"]),
                expected_tool=item.get("expected_tool"),
                expected_args=dict(item.get("expected_args") or {}),
                wav_path=str(item["wav_path"]),
                language_group=str(item.get("language_group", "hinglish")),
                is_negated=bool(item.get("is_negated", False)),
                requires_clarification=bool(item.get("requires_clarification", False)),
            )
        )
    return out
