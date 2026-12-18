"""Validated multilingual TemplateRegistry, safe placeholder substitution, & bounded variation."""

from __future__ import annotations

import json
import re
from collections import deque
from pathlib import Path
from typing import Any

from jarvis_lite.responses.models import ResponseKind, ResponseTemplate, TemplateVariant

_PLACEHOLDER_RE = re.compile(r"\{([^{}]+)\}")
_SAFE_IDENT_RE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
_UNSAFE_TMPL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]|<\s*(?:/\s*)?(?:speak|voice|prosody|break|phoneme|sub|\?xml)\b", re.IGNORECASE)


def render_safe_template(template_str: str, facts: dict[str, Any]) -> str:
    """Substitute restricted {identifier} keys once without Python formatting/eval/recursion."""
    def _repl(m: re.Match[str]) -> str:
        key = m.group(1)
        if not _SAFE_IDENT_RE.match(key):
            raise ValueError(f"Unsafe placeholder syntax '{{{key}}}'.")
        val = facts.get(key, "")
        # Treat values strictly as inert data; strip control chars/markup tags cleanly
        s = str(val)
        return re.sub(r"[\x00-\x1f\x7f]", " ", s)

    rendered = _PLACEHOLDER_RE.sub(_repl, template_str)
    return re.sub(r"[ \t]{2,}", " ", rendered).strip()


class TemplateRegistry:
    """Loads, validates, & serves reviewed EN/HI/Hinglish response templates with safe reload."""

    def __init__(self, *, templates_dir: Path) -> None:
        self._templates_dir = Path(templates_dir).resolve()
        self._templates: list[ResponseTemplate] = []
        self._revisions: dict[str, str] = {}
        self.reload()

    def _validate_and_parse_file(self, path: Path, expected_locale: str) -> tuple[str, list[ResponseTemplate]]:
        if not path.is_file():
            raise ValueError(f"Missing response templates file: {path}")
        raw = json.loads(path.read_text(encoding="utf-8"))
        rev = str(raw.get("revision", "1"))
        file_loc = str(raw.get("locale", "")).strip().lower()
        if file_loc != expected_locale:
            raise ValueError(f"Template file '{path.name}' locale '{file_loc}' != expected '{expected_locale}'.")

        parsed: list[ResponseTemplate] = []
        seen_ids: set[str] = set()
        for item in raw.get("templates") or []:
            tid = str(item.get("template_id", "")).strip()
            if not tid or tid in seen_ids:
                raise ValueError(f"Invalid or duplicate template_id '{tid}' in {path.name}.")
            seen_ids.add(tid)
            rk = ResponseKind(str(item["response_kind"]))
            pers = str(item["personality"]).strip().lower()
            op_fam = str(item.get("operation_family", "default")).strip()
            req_facts = tuple(str(f).strip() for f in (item.get("required_facts") or ()))

            variants: list[TemplateVariant] = []
            for var in item.get("variants") or []:
                disp = str(var.get("display_template", ""))
                sp = str(var.get("speech_template", ""))
                if not disp or not sp or len(disp) > 500 or len(sp) > 500:
                    raise ValueError(f"Empty or oversized variant in template '{tid}'.")
                if _UNSAFE_TMPL_RE.search(disp) or _UNSAFE_TMPL_RE.search(sp):
                    raise ValueError(f"Unsafe control/SSML markup in template '{tid}'.")
                # Validate every placeholder is a restricted identifier only
                for tmpl_s in (disp, sp):
                    for m in _PLACEHOLDER_RE.finditer(tmpl_s):
                        ph = m.group(1)
                        if not _SAFE_IDENT_RE.match(ph):
                            raise ValueError(f"Disallowed placeholder '{{{ph}}}' in template '{tid}'.")
                variants.append(TemplateVariant(display_template=disp, speech_template=sp))
            if not variants:
                raise ValueError(f"Template '{tid}' has no variants.")

            parsed.append(
                ResponseTemplate(
                    template_id=tid,
                    response_kind=rk,
                    personality=pers,
                    locale=expected_locale,
                    operation_family=op_fam,
                    required_facts=req_facts,
                    variants=tuple(variants),
                )
            )
        return rev, parsed

    def reload(self) -> None:
        new_templates: list[ResponseTemplate] = []
        new_revs: dict[str, str] = {}
        for loc in ("en", "hi", "hinglish"):
            rev, items = self._validate_and_parse_file(self._templates_dir / f"{loc}.json", loc)
            new_revs[loc] = rev
            new_templates.extend(items)
        # Atomic swap: preserves prior valid registry if any file failed validation above
        self._templates = new_templates
        self._revisions = new_revs

    @property
    def revisions(self) -> dict[str, str]:
        return dict(self._revisions)

    @property
    def templates(self) -> tuple[ResponseTemplate, ...]:
        return tuple(self._templates)

    def select_template(
        self,
        *,
        response_kind: ResponseKind,
        personality: str,
        locale: str,
        operation_family: str = "default",
        facts: dict[str, Any] | None = None,
    ) -> ResponseTemplate:
        facts_d = facts or {}
        loc = locale if locale in {"en", "hi", "hinglish"} else "hinglish"
        # Exact match first -> fallback personality classic_jarvis -> fallback operation_family default -> fallback locale en
        search_order = [
            (pers, fam, l_cand)
            for l_cand in dict.fromkeys((loc, "en"))
            for fam in dict.fromkeys((operation_family, "default"))
            for pers in dict.fromkeys((personality, "classic_jarvis"))
        ]
        for pers, fam, l_cand in search_order:
            for tmpl in self._templates:
                if (
                    tmpl.response_kind == response_kind
                    and tmpl.personality == pers
                    and tmpl.operation_family == fam
                    and tmpl.locale == l_cand
                    and all(k in facts_d and facts_d[k] not in (None, "") for k in tmpl.required_facts)
                ):
                    return tmpl
        raise ValueError(
            f"No matching template for kind={response_kind.value}, personality={personality}, locale={loc}, family={operation_family}."
        )


class ResponseVariationSelector:
    """Bounded session-local variant selector avoiding repetitive wording."""

    def __init__(self, *, history_limit: int = 5, enabled: bool = True) -> None:
        self._limit = max(1, min(int(history_limit), 20))
        self._enabled = bool(enabled)
        self._recent: deque[tuple[str, int]] = deque(maxlen=self._limit)
        self._counter = 0

    def choose_variant(
        self,
        template: ResponseTemplate,
        *,
        deterministic_index: int | None = None,
    ) -> TemplateVariant:
        variants = template.variants
        if len(variants) == 1 or not self._enabled:
            return variants[0]
        if deterministic_index is not None:
            return variants[deterministic_index % len(variants)]

        recent_idxs = {idx for tid, idx in self._recent if tid == template.template_id}
        for offset in range(len(variants)):
            cand = (self._counter + offset) % len(variants)
            if cand not in recent_idxs:
                self._counter += 1
                self._recent.append((template.template_id, cand))
                return variants[cand]
        cand = self._counter % len(variants)
        self._counter += 1
        self._recent.append((template.template_id, cand))
        return variants[cand]
