"""Controlled phrase-first Roman Hindi -> Devanagari conversion with context guards."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.voice.text_normalization.language_detection import is_hindi_clause
from jarvis_lite.voice.text_normalization.models import TransformationEdit

_ENGLISH_MAIN_LOOKAHEAD_RE = re.compile(
    r"^\s+(?:function|method|thread|window|menu|screen|loop|file|module|branch|program|entry|class)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RomanHindiRule:
    source: str
    target: str
    priority: int
    only_in_hindi_clause: bool = False
    requires_hindi_context: bool = False


class RomanHindiConverter:
    """Phrase-first Roman Hindi converter preserving English brands, names, & ambiguous words."""

    def __init__(self, *, rules: tuple[RomanHindiRule, ...], revision: str = "1") -> None:
        self._revision = revision
        ordered = sorted(rules, key=lambda r: (-r.priority, -len(r.source), r.source))
        self._compiled: list[tuple[re.Pattern[str], RomanHindiRule]] = [
            (re.compile(rf"(?<![A-Za-z0-9_]){re.escape(r.source)}(?![A-Za-z0-9_])", re.IGNORECASE), r)
            for r in ordered
        ]

    @classmethod
    def from_json_file(cls, path: Path) -> "RomanHindiConverter":
        if not path.is_file():
            return cls(rules=(), revision="missing")
        data = json.loads(path.read_text(encoding="utf-8"))
        rules: list[RomanHindiRule] = []
        for item in data.get("phrases") or []:
            rules.append(
                RomanHindiRule(
                    source=str(item["source"]).strip(),
                    target=str(item["target"]).strip(),
                    priority=int(item.get("priority", 90)),
                    only_in_hindi_clause=bool(item.get("only_in_hindi_clause", False)),
                )
            )
        for item in data.get("words") or []:
            rules.append(
                RomanHindiRule(
                    source=str(item["source"]).strip(),
                    target=str(item["target"]).strip(),
                    priority=10,
                    only_in_hindi_clause=bool(item.get("only_in_hindi_clause", False)),
                    requires_hindi_context=bool(item.get("requires_hindi_context", False)),
                )
            )
        return cls(rules=tuple(rules), revision=str(data.get("revision", "1")))

    @property
    def revision(self) -> str:
        return self._revision

    def convert(self, text: str, *, allow_hindi_context: bool = True) -> tuple[str, list[TransformationEdit]]:
        if not text or not self._compiled:
            return text, []

        clause_is_hi = allow_hindi_context and is_hindi_clause(text)
        matches: list[tuple[int, int, RomanHindiRule]] = []
        occupied: list[tuple[int, int]] = []

        def _overlaps(s: int, e: int) -> bool:
            return any(not (e <= os or s >= oe) for os, oe in occupied)

        for pat, rule in self._compiled:
            for m in pat.finditer(text):
                s, e = m.span()
                if _overlaps(s, e):
                    continue
                if rule.only_in_hindi_clause and not clause_is_hi:
                    continue
                if rule.requires_hindi_context:
                    if not clause_is_hi:
                        continue
                    if rule.source.lower() == "main" and _ENGLISH_MAIN_LOOKAHEAD_RE.match(text[e:]):
                        continue
                occupied.append((s, e))
                matches.append((s, e, rule))

        if not matches:
            return text, []

        matches.sort(key=lambda t: t[0])
        parts: list[str] = []
        edits: list[TransformationEdit] = []
        cursor = 0
        for s, e, rule in matches:
            parts.append(text[cursor:s])
            parts.append(rule.target)
            edits.append(
                TransformationEdit(
                    rule_id=f"roman_hindi.{rule.source}",
                    stage="roman_hindi",
                    source_span=(s, e),
                    source_text=text[s:e],
                    replacement_text=rule.target,
                )
            )
            cursor = e
        parts.append(text[cursor:])
        return "".join(parts), edits
