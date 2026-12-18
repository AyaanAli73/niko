"""Deterministic domain candidate selection producing an immutable CandidateCatalogSnapshot."""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid

from jarvis_lite.brain.aliases import AliasResolver
from jarvis_lite.brain.planning.action_schema import CandidateCatalogSnapshot, utc_now_iso
from jarvis_lite.brain.planning.tool_catalog import (
    CompactToolEntry,
    ToolCatalogBuilder,
    compute_policy_revision,
)
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.registry import ToolRegistry

_DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "APPLICATION": (
        "app",
        "application",
        "open",
        "launch",
        "start",
        "editor",
        "code",
        "coding",
        "ide",
        "internet",
        "browser",
        "chrome",
        "edge",
        "notepad",
        "calculator",
        "spotify",
        "vlc",
        "paint",
        "explorer",
        "kholo",
        "khol",
        "chalao",
        "chalana",
        "chalu",
        "खोलो",
        "खोलना",
        "ब्राउज़र",
        "एडिटर",
    ),
    "AUDIO": (
        "volume",
        "sound",
        "audio",
        "mute",
        "unmute",
        "louder",
        "quieter",
        "quiet",
        "loud",
        "awaaz",
        "awaz",
        "kam",
        "zyada",
        "badhao",
        "ghatao",
        "dhimi",
        "tez",
        "आवाज़",
        "आवाज",
        "कम",
        "बढ़ाओ",
    ),
    "BROWSER": (
        "google",
        "youtube",
        "yt",
        "search",
        "find",
        "look up",
        "website",
        "url",
        "browse",
        "internet",
        "tab",
        "tabs",
        "video",
        "play",
        "pause",
        "resume",
        "tutorial",
        "tutorials",
        "dhundo",
        "khojo",
        "chalana",
        "खोजो",
        "ढूंढो",
        "यूट्यूब",
        "गूगल",
    ),
    "WINDOW": (
        "window",
        "minimize",
        "maximize",
        "restore",
        "focus",
        "switch",
        "windows",
        "chhota",
        "bada",
        "सामने",
        "विंडो",
    ),
    "FILES": (
        "file",
        "files",
        "folder",
        "folders",
        "downloads",
        "documents",
        "desktop",
        "pdf",
        "find",
        "search",
        "recent",
        "latest",
        "dhundo",
        "फाइल",
        "फोल्डर",
    ),
    "DOCUMENTS": (
        "document",
        "doc",
        "report",
        "open",
        "metadata",
        "file",
        "read",
    ),
    "WORKFLOWS": (
        "workflow",
        "workspace",
        "setup",
        "project",
        "coding workspace",
        "study workspace",
        "python project",
        "web project",
    ),
}

_FALLBACK_CORE_ORDER = (
    "apps.open",
    "audio.set_volume",
    "audio.decrease_volume",
    "audio.increase_volume",
    "browser.search_google",
    "browser.search_youtube",
)


class CandidateSelector:
    """Deterministically picks a compact candidate tool subset for constrained prompting."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        config: JarvisConfig | None = None,
        alias_resolver: AliasResolver | None = None,
    ) -> None:
        self._registry = tool_registry
        self._config = config
        self._catalog = ToolCatalogBuilder(tool_registry, config)
        pref_browser = config.applications.preferred_browser if config else "google_chrome"
        self._aliases = alias_resolver or AliasResolver(preferred_browser=pref_browser)

    def select_candidates(
        self,
        *,
        user_text: str,
        request_id: str,
        category_filter: str | None = None,
        max_tools: int | None = None,
        ttl_seconds: float = 60.0,
    ) -> tuple[list[CompactToolEntry], CandidateCatalogSnapshot]:
        limit = max_tools if max_tools is not None else (
            self._config.ai.planner.max_candidate_tools if self._config else 6
        )
        limit = max(1, min(int(limit), 8))

        eligible = self._catalog.build_eligible_entries(category=category_filter, only_operational=True)
        if not eligible:
            snap = CandidateCatalogSnapshot(
                catalog_id=f"cat-{uuid.uuid4().hex[:10]}",
                request_id=request_id,
                schema_version=1,
                selected_tool_ids=(),
                tool_schema_versions={},
                allowed_argument_domains={},
                policy_revision=compute_policy_revision(self._config),
                catalog_hash="",
                created_at=utc_now_iso(),
                expires_at=utc_now_iso(offset_seconds=ttl_seconds),
                expires_monotonic=time.monotonic() + ttl_seconds,
            )
            return [], snap

        text_lower = " ".join(user_text.lower().split())
        tokens = set(re.findall(r"[\w\u0900-\u097f]+", text_lower))

        domain_scores: dict[str, int] = {cat: 0 for cat in _DOMAIN_KEYWORDS}
        for cat, keywords in _DOMAIN_KEYWORDS.items():
            for kw in keywords:
                if " " in kw:
                    if kw in text_lower:
                        domain_scores[cat] += 3
                elif kw in tokens:
                    domain_scores[cat] += 2

        # Bonus if an approved application/browser alias appears explicitly
        for tok in tokens:
            if self._aliases.resolve_application(tok).resolved:
                domain_scores["APPLICATION"] += 3
                domain_scores["WINDOW"] += 1

        # Rank each tool deterministically
        scored: list[tuple[int, str, CompactToolEntry]] = []
        for entry in eligible:
            score = domain_scores.get(entry.category, 0) * 10
            tid_words = set(re.split(r"[._]", entry.tool_id.lower()))
            overlap = len(tokens & tid_words)
            score += overlap * 6
            if entry.tool_id in _FALLBACK_CORE_ORDER:
                score += 2
            # Prioritize high-signal concrete action tools slightly above status inspection unless asked
            if any(q in tokens for q in ("status", "kitna", "kitni", "list", "running", "active", "installed", "show", "dikhao")):
                if entry.tool_id.endswith(("status", "list", "active", "get_volume", "get_mute", "list_roots", "get_metadata")):
                    score += 8
            elif entry.tool_id in {"apps.open", "audio.set_volume", "audio.decrease_volume", "audio.increase_volume", "browser.search_google", "browser.search_youtube", "files.find", "documents.open", "workflows.run"}:
                score += 4
            scored.append((score, entry.tool_id, entry))

        scored.sort(key=lambda item: (-item[0], item[1]))
        # Preserve multi-domain alternatives (cap single category at 3 initially so e.g. BROWSER doesn't crowd out APPLICATION)
        selected: list[CompactToolEntry] = []
        cat_counts: dict[str, int] = {}
        overflow: list[CompactToolEntry] = []
        for _score, _tid, entry in scored:
            if len(selected) >= limit:
                break
            c_cnt = cat_counts.get(entry.category, 0)
            if c_cnt < 3:
                selected.append(entry)
                cat_counts[entry.category] = c_cnt + 1
            else:
                overflow.append(entry)
        for entry in overflow:
            if len(selected) >= limit:
                break
            selected.append(entry)

        selected_ids = tuple(e.tool_id for e in selected)
        schema_vers = {e.tool_id: e.schema_version for e in selected}
        domains = {e.tool_id: e.allowed_domain_summary() for e in selected}
        policy_rev = compute_policy_revision(self._config)
        hash_payload = json.dumps(
            {
                "selected_tool_ids": list(selected_ids),
                "schema_versions": schema_vers,
                "domains": domains,
                "policy_revision": policy_rev,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        cat_hash = hashlib.sha256(hash_payload.encode("utf-8")).hexdigest()[:24]
        now_m = time.monotonic()
        snapshot = CandidateCatalogSnapshot(
            catalog_id=f"cat-{uuid.uuid4().hex[:10]}",
            request_id=request_id,
            schema_version=1,
            selected_tool_ids=selected_ids,
            tool_schema_versions=schema_vers,
            allowed_argument_domains=domains,
            policy_revision=policy_rev,
            catalog_hash=cat_hash,
            created_at=utc_now_iso(),
            expires_at=utc_now_iso(offset_seconds=ttl_seconds),
            expires_monotonic=now_m + ttl_seconds,
        )
        return selected, snapshot
