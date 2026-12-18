"""Versioned brand, application, & technical vocabulary lexicon (speech-only; strict token boundaries)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import VoiceTtsPronunciationConfig
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.text_normalization.models import TransformationEdit

_UNSAFE_OVERRIDE_RE = re.compile(r"[\x00-\x1f\x7f<>]|<\s*(?:speak|voice|phoneme|break)\b", re.IGNORECASE)
_TOKEN_BOUNDARY_FMT = r"(?<![A-Za-z0-9_]){pat}(?![A-Za-z0-9_])"


@dataclass(frozen=True)
class LexiconEntry:
    term: str
    aliases: tuple[str, ...]
    language: str  # "en" or "hi"
    spoken_text: str
    spoken_by_term: dict[str, str]
    match_mode: str  # "whole_token", "whole_phrase", or "exact_symbol"
    case_sensitive: bool
    source: str
    enabled: bool
    alternatives: tuple[str, ...] = ()

    def spoken_for(self, matched_surface: str) -> str:
        for k, v in self.spoken_by_term.items():
            if k.lower() == matched_surface.lower():
                return v
        return self.spoken_text


@dataclass(frozen=True)
class LexiconLoadResult:
    revision: str
    entries: tuple[LexiconEntry, ...]
    app_registry_brands: tuple[str, ...]
    validation_errors: tuple[str, ...] = ()


def _validate_entry_dict(item: dict[str, Any], *, index: int) -> tuple[LexiconEntry | None, str | None]:
    term = str(item.get("term", "")).strip()
    spoken = str(item.get("spoken_text", "")).strip()
    lang = str(item.get("language", "")).strip().lower()
    mode = str(item.get("match_mode", "whole_token")).strip().lower()
    if not term or not spoken:
        return None, f"Entry #{index}: 'term' and 'spoken_text' must be non-empty."
    if len(term) > 80 or len(spoken) > 120:
        return None, f"Entry '{term}': oversized term or spoken_text."
    if _UNSAFE_OVERRIDE_RE.search(term) or _UNSAFE_OVERRIDE_RE.search(spoken):
        return None, f"Entry '{term}': control characters or SSML markup disallowed."
    if lang not in {"en", "hi"}:
        return None, f"Entry '{term}': unsupported language '{lang}' (expected 'en' or 'hi')."
    if mode not in {"whole_token", "whole_phrase", "exact_symbol"}:
        return None, f"Entry '{term}': unsupported match_mode '{mode}'."
    aliases = tuple(str(a).strip() for a in (item.get("aliases") or ()) if str(a).strip())
    sbt = {str(k).strip(): str(v).strip() for k, v in (item.get("spoken_by_term") or {}).items()}
    for v in sbt.values():
        if _UNSAFE_OVERRIDE_RE.search(v) or len(v) > 120:
            return None, f"Entry '{term}': invalid spoken_by_term replacement."
    alts = tuple(str(a).strip() for a in (item.get("alternatives") or ()) if str(a).strip())
    return (
        LexiconEntry(
            term=term,
            aliases=aliases,
            language=lang,
            spoken_text=spoken,
            spoken_by_term=sbt,
            match_mode=mode,
            case_sensitive=bool(item.get("case_sensitive", False)),
            source=str(item.get("source", "reviewed_builtin")),
            enabled=bool(item.get("enabled", True)),
            alternatives=alts,
        ),
        None,
    )


def _load_lexicon_file(path: Path, *, strict: bool = False) -> tuple[str, list[LexiconEntry], list[str]]:
    if not path.is_file():
        return "missing", [], ([f"Missing lexicon file: {path}"] if strict else [])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return "invalid", [], [f"Invalid JSON in '{path.name}': {exc}"]
    rev = str(data.get("revision", "unknown"))
    entries: list[LexiconEntry] = []
    errs: list[str] = []
    for idx, item in enumerate(data.get("entries") or []):
        if not isinstance(item, dict):
            errs.append(f"{path.name} entry #{idx}: expected JSON object.")
            continue
        parsed, err = _validate_entry_dict(item, index=idx)
        if err:
            errs.append(f"{path.name}: {err}")
        elif parsed is not None:
            entries.append(parsed)
    return rev, entries, errs


def load_pronunciation_lexicons(
    *,
    config: VoiceTtsPronunciationConfig,
    project_root: Path,
    fail_on_invalid_overrides: bool = True,
) -> LexiconLoadResult:
    root = Path(project_root).resolve()
    all_entries: list[LexiconEntry] = []
    revs: list[str] = []
    errs: list[str] = []

    if config.technical_terms_enabled:
        r_t, e_t, er_t = _load_lexicon_file((root / config.technical_terms_path).resolve(), strict=True)
        revs.append(f"tech:{r_t}")
        all_entries.extend(e_t)
        errs.extend(er_t)
    if config.brand_names_enabled:
        r_b, e_b, er_b = _load_lexicon_file((root / config.brands_path).resolve(), strict=True)
        revs.append(f"brands:{r_b}")
        all_entries.extend(e_b)
        errs.extend(er_b)
    if config.user_overrides_enabled:
        upath = (root / config.user_overrides_path).resolve()
        if upath.is_file():
            r_u, e_u, er_u = _load_lexicon_file(upath, strict=False)
            if er_u and fail_on_invalid_overrides:
                raise TtsError("TTS_SYNTHESIS_FAILED", f"Invalid user pronunciation override config: {'; '.join(er_u)}")
            revs.append(f"user:{r_u}")
            all_entries.extend(e_u)
            errs.extend(er_u)

    app_brands: list[str] = []
    try:
        from jarvis_lite.tools.application_registry.registry import ApplicationRegistry

        reg = ApplicationRegistry(load_builtin=True)
        app_brands = [a.display_name for a in reg.list_applications()]
    except Exception:  # noqa: BLE001
        app_brands = []

    return LexiconLoadResult(
        revision="|".join(revs) or "none",
        entries=tuple(all_entries),
        app_registry_brands=tuple(app_brands),
        validation_errors=tuple(errs),
    )


class PronunciationLexiconEngine:
    """Applies longest-match whole-token/exact-symbol spoken pronunciations safely."""

    def __init__(self, load_result: LexiconLoadResult) -> None:
        self._load_result = load_result
        self._rules: dict[str, list[tuple[re.Pattern[str], LexiconEntry]]] = {"en": [], "hi": []}
        self._compile()

    @property
    def revision(self) -> str:
        return self._load_result.revision

    @property
    def entries(self) -> tuple[LexiconEntry, ...]:
        return self._load_result.entries

    def _compile(self) -> None:
        # User overrides take priority over built-in rules, then longer surface forms first.
        def _priority(e: LexiconEntry) -> int:
            return 2 if e.source == "user_override" else 1

        expanded: dict[str, list[tuple[int, int, re.Pattern[str], LexiconEntry]]] = {"en": [], "hi": []}
        for entry in self._load_result.entries:
            if not entry.enabled:
                continue
            surfaces = (entry.term,) + entry.aliases
            for surf in surfaces:
                flags = 0 if entry.case_sensitive else re.IGNORECASE
                if entry.match_mode == "exact_symbol":
                    pat_str = rf"(?<![A-Za-z0-9_]){re.escape(surf)}(?![A-Za-z0-9_+#])(?!\.\w)"
                else:
                    pat_str = _TOKEN_BOUNDARY_FMT.format(pat=re.escape(surf))
                expanded[entry.language].append((_priority(entry), len(surf), re.compile(pat_str, flags), entry))

        for lang_key in ("en", "hi"):
            expanded[lang_key].sort(key=lambda t: (-t[0], -t[1]))
            self._rules[lang_key] = [(pat, ent) for _, _, pat, ent in expanded[lang_key]]

    def lookup(self, term: str, *, language: str = "en") -> list[LexiconEntry]:
        q = term.strip().lower()
        return [
            e
            for e in self._load_result.entries
            if e.enabled
            and e.language == language
            and (e.term.lower() == q or any(a.lower() == q for a in e.aliases))
        ]

    def apply(self, text: str, *, language: str) -> tuple[str, list[TransformationEdit]]:
        lang_key = "hi" if language.startswith("hi") else "en"
        rules = self._rules.get(lang_key, [])
        if not rules or not text:
            return text, []

        # Collect non-overlapping left-to-right matches using priority order without mutating previously inserted text!
        matches: list[tuple[int, int, str, LexiconEntry]] = []
        occupied: list[tuple[int, int]] = []

        def _overlaps(s: int, e: int) -> bool:
            return any(not (e <= os or s >= oe) for os, oe in occupied)

        for pat, entry in rules:
            for m in pat.finditer(text):
                s, e = m.span()
                if _overlaps(s, e):
                    continue
                rep = entry.spoken_for(m.group(0))
                matches.append((s, e, rep, entry))
                occupied.append((s, e))

        if not matches:
            return text, []

        matches.sort(key=lambda t: t[0])
        out_parts: list[str] = []
        edits: list[TransformationEdit] = []
        cursor = 0
        for s, e, rep, entry in matches:
            out_parts.append(text[cursor:s])
            out_parts.append(rep)
            edits.append(
                TransformationEdit(
                    rule_id=f"lexicon.{entry.source}.{entry.term}",
                    stage="lexicon",
                    source_span=(s, e),
                    source_text=text[s:e],
                    replacement_text=rep,
                )
            )
            cursor = e
        out_parts.append(text[cursor:])
        return "".join(out_parts), edits
