"""Centralized multilingual verb, application, and root alias resolution."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.brain.models import SemanticAction
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver

VERB_ALIASES: dict[SemanticAction, tuple[str, ...]] = {
    SemanticAction.OPEN: (
        "open",
        "launch",
        "start",
        "kholo",
        "khol do",
        "kholna",
        "chalu karo",
        "open karo",
        "open kar do",
        "खोलो",
        "खोल दो",
        "चलाओ",
    ),
    SemanticAction.CLOSE: (
        "close",
        "band karo",
        "band kar do",
        "close kar do",
        "बंद करो",
        "बंद कर दो",
    ),
    SemanticAction.SEARCH: (
        "search",
        "find",
        "dhundo",
        "khojo",
        "search karo",
        "search kar do",
        "खोजो",
        "ढूंढो",
        "सर्च करो",
    ),
    SemanticAction.PLAY: ("play", "chalao", "play karo", "चलाओ"),
    SemanticAction.PAUSE: ("pause", "pause karo", "roko", "रोको", "रोककर रखो"),
    SemanticAction.RESUME: ("resume", "resume karo", "aage chalao", "फिर से चलाओ"),
    SemanticAction.STOP: ("stop", "cancel", "rok do", "band karo", "रोक दो"),
    SemanticAction.CREATE: (
        "create",
        "make",
        "banao",
        "bana do",
        "create karo",
        "बनाओ",
        "बना दो",
    ),
    SemanticAction.RENAME: ("rename", "naam badlo", "rename karo", "नाम बदलो"),
    SemanticAction.TYPE: ("type", "insert", "write", "likho", "type karo", "लिखो"),
    SemanticAction.READ: ("read", "padho", "read karo", "पढ़ो"),
    SemanticAction.APPEND: ("append", "add", "jodo", "add karo", "जोड़ो"),
    SemanticAction.EDIT: ("edit", "replace", "badlo", "edit karo", "बदलो"),
    SemanticAction.SHOW: ("show", "display", "list", "dikhao", "batao", "दिखाओ", "बताओ"),
    SemanticAction.SET: ("set", "adjust", "kar do", "set karo", "सेट करो", "कर दो"),
    SemanticAction.INCREASE: ("increase", "raise", "up", "badhao", "बढ़ाओ"),
    SemanticAction.DECREASE: ("decrease", "lower", "down", "ghatao", "kam karo", "घटाओ", "कम करो"),
    SemanticAction.MUTE: ("mute", "mute karo", "awaaz band karo", "आवाज़ बंद करो"),
    SemanticAction.UNMUTE: ("unmute", "unmute karo", "awaaz chalu karo", "आवाज़ चालू करो"),
    SemanticAction.FOCUS: ("focus", "switch to", "saamne lao", "par switch karo", "सामने लाओ"),
    SemanticAction.MINIMIZE: ("minimize", "minimize karo", "chhota karo", "मिनिमाइज़ करो"),
    SemanticAction.MAXIMIZE: ("maximize", "maximize karo", "bada kar do", "मैक्सिमाइज़ करो"),
    SemanticAction.RESTORE: ("restore", "restore karo", "normal size karo", "normal karo"),
}

_EXTRA_SAFE_APP_ALIASES: dict[str, str] = {
    "web browser": "__PREFERRED_BROWSER__",
    "internet browser": "__PREFERRED_BROWSER__",
    "ब्राउज़र": "__PREFERRED_BROWSER__",
    "ब्राउजर": "__PREFERRED_BROWSER__",
    "क्रोम ब्राउज़र": "google_chrome",
    "एज": "microsoft_edge",
    "फ़ायरफ़ॉक्स": "mozilla_firefox",
    "फायरफॉक्स": "mozilla_firefox",
    "नोटपैड": "notepad",
    "वीएस कोड": "vscode",
    "वीएसकोड": "vscode",
    "पेंट": "paint",
    "स्पॉटिफाई": "spotify",
    "वीएलसी": "vlc",
    "फाइल एक्सप्लोरर": "file_explorer",
    "फ़ाइल एक्सप्लोरर": "file_explorer",
    "सेटिंग्स": "windows_settings",
    "टास्क मैनेजर": "task_manager",
}

_ROOT_ALIASES: dict[str, str] = {
    "desktop": "desktop",
    "desk": "desktop",
    "डेस्कटॉप": "desktop",
    "documents": "documents",
    "document": "documents",
    "docs": "documents",
    "डॉक्यूमेंट्स": "documents",
    "downloads": "downloads",
    "download": "downloads",
    "डाउनलोड्स": "downloads",
    "projects": "projects",
    "project": "projects",
    "प्रोजेक्ट्स": "projects",
}

_PROVIDER_ALIASES: dict[str, str] = {
    "google": "google",
    "गूगल": "google",
    "youtube": "youtube",
    "yt": "youtube",
    "यूट्यूब": "youtube",
}

# Explicit distinctions: never confuse Visual Studio IDE (not registered) with VS Code
_NON_EQUIVALENT_APP_NAMES: frozenset[str] = frozenset({"visual studio", "ms word", "microsoft word", "photoshop"})


@dataclass(frozen=True)
class AliasResolutionResult:
    resolved: bool
    canonical_id: str | None = None
    matched_alias: str | None = None
    ambiguous: bool = False
    candidates: tuple[str, ...] = ()
    is_generic_browser: bool = False


class AliasResolver:
    """Resolves application, root folder, and provider aliases from existing trusted registries."""

    def __init__(
        self,
        *,
        app_registry: ApplicationRegistry | None = None,
        preferred_browser: str = "google_chrome",
    ) -> None:
        self._app_registry = app_registry or ApplicationRegistry()
        self._preferred_browser = (preferred_browser or "google_chrome").strip().lower()
        self._app_resolver = ApplicationResolver(
            self._app_registry,
            preferred_browser=self._preferred_browser,
        )
        self._sorted_aliases = self._build_sorted_alias_table()

    @property
    def app_registry(self) -> ApplicationRegistry:
        return self._app_registry

    @property
    def preferred_browser(self) -> str:
        return self._preferred_browser

    def _build_sorted_alias_table(self) -> tuple[tuple[str, str], ...]:
        table: dict[str, str] = {}
        for a in self._app_registry.list_applications():
            table[a.app_id.lower()] = a.app_id
            table[a.display_name.lower()] = a.app_id
            for raw_al in a.aliases:
                norm = " ".join(raw_al.strip().lower().split())
                if norm and norm not in table:
                    table[norm] = a.app_id
        for extra_k, target_id in _EXTRA_SAFE_APP_ALIASES.items():
            resolved = self._preferred_browser if target_id == "__PREFERRED_BROWSER__" else target_id
            if self._app_registry.get(resolved) is not None and extra_k not in table:
                table[extra_k] = resolved
        table["browser"] = self._preferred_browser if self._app_registry.get(self._preferred_browser) else "google_chrome"
        return tuple(sorted(table.items(), key=lambda kv: (-len(kv[0]), kv[0])))

    def all_known_tokens(self) -> frozenset[str]:
        tokens: set[str] = set()
        for al, _ in self._sorted_aliases:
            tokens.update(al.split())
        tokens.update(_ROOT_ALIASES.keys())
        tokens.update(_PROVIDER_ALIASES.keys())
        return frozenset(tokens)

    def resolve_application(self, text: str) -> AliasResolutionResult:
        cleaned = " ".join(text.strip().lower().split())
        if not cleaned or cleaned in _NON_EQUIVALENT_APP_NAMES:
            return AliasResolutionResult(resolved=False)

        # Reject path-like or namespace inputs as application aliases
        if any(sep in cleaned for sep in ("\\", "/", ":")):
            return AliasResolutionResult(resolved=False)

        res = self._app_resolver.resolve(cleaned)
        if res.found and res.definition is not None:
            return AliasResolutionResult(
                resolved=True,
                canonical_id=res.definition.app_id,
                matched_alias=cleaned,
                is_generic_browser=cleaned in {"browser", "web browser", "internet browser", "ब्राउज़र", "ब्राउजर"},
            )

        mapped = _EXTRA_SAFE_APP_ALIASES.get(cleaned)
        if mapped:
            target = self._preferred_browser if mapped == "__PREFERRED_BROWSER__" else mapped
            defn = self._app_registry.get(target)
            if defn is not None:
                return AliasResolutionResult(
                    resolved=True,
                    canonical_id=defn.app_id,
                    matched_alias=cleaned,
                    is_generic_browser=(mapped == "__PREFERRED_BROWSER__"),
                )

        return AliasResolutionResult(resolved=False)

    def resolve_root(self, text: str) -> str | None:
        cleaned = " ".join(text.strip().lower().split())
        return _ROOT_ALIASES.get(cleaned)

    def resolve_provider(self, text: str) -> str | None:
        cleaned = " ".join(text.strip().lower().split())
        return _PROVIDER_ALIASES.get(cleaned)

    def list_aliases_summary(self) -> dict[str, object]:
        return {
            "preferred_browser": self._preferred_browser,
            "applications": {
                a.app_id: list(a.aliases)
                for a in self._app_registry.list_applications()
            },
            "roots": dict(_ROOT_ALIASES),
            "providers": dict(_PROVIDER_ALIASES),
            "semantic_verbs": {k.value: list(v) for k, v in VERB_ALIASES.items()},
        }
