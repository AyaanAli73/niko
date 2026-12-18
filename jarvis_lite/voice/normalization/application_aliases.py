"""Application & web-service alias resolution backed strictly by ApplicationRegistry."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from jarvis_lite.brain.aliases import AliasResolver
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry

# Reviewed voice-specific Devanagari/Hinglish pronunciations for supported applications.
VOICE_APP_PRONUNCIATION_ALIASES: tuple[tuple[str, str, bool], ...] = (
    ("google chrome", "google_chrome", False),
    ("गूगल क्रोम", "google_chrome", False),
    ("chrome browser", "google_chrome", False),
    ("क्रोम ब्राउज़र", "google_chrome", False),
    ("क्रोम ब्राउजर", "google_chrome", False),
    ("chrome", "google_chrome", False),
    ("क्रोम", "google_chrome", False),
    ("microsoft edge", "microsoft_edge", False),
    ("माइक्रोसॉफ्ट एज", "microsoft_edge", False),
    ("edge", "microsoft_edge", False),
    ("एज", "microsoft_edge", False),
    ("visual studio code", "vscode", False),
    ("वीएस कोड", "vscode", False),
    ("वी एस कोड", "vscode", False),
    ("वीएसकोड", "vscode", False),
    ("vs code", "vscode", False),
    ("vscode", "vscode", False),
    ("code editor", "vscode", False),
    ("notepad", "notepad", False),
    ("note pad", "notepad", False),
    ("नोटपैड", "notepad", False),
    ("नोट पैड", "notepad", False),
    ("calculator", "calculator", False),
    ("कैलकुलेटर", "calculator", False),
    ("कैलक्यूलेटर", "calculator", False),
    ("calc", "calculator", False),
    ("file explorer", "file_explorer", False),
    ("windows explorer", "file_explorer", False),
    ("फाइल एक्सप्लोरर", "file_explorer", False),
    ("फ़ाइल एक्सप्लोरर", "file_explorer", False),
    ("firefox", "mozilla_firefox", False),
    ("फ़ायरफ़ॉक्स", "mozilla_firefox", False),
    ("फायरफॉक्स", "mozilla_firefox", False),
    ("brave", "brave", False),
    ("spotify", "spotify", False),
    ("स्पॉटिफाई", "spotify", False),
    ("vlc", "vlc", False),
    ("वीएलसी", "vlc", False),
    ("paint", "paint", False),
    ("mspaint", "paint", False),
    ("पेंट", "paint", False),
    ("task manager", "task_manager", False),
    ("टास्क मैनेजर", "task_manager", False),
    ("settings", "windows_settings", False),
    ("सेटिंग्स", "windows_settings", False),
    ("web browser", "__PREFERRED_BROWSER__", True),
    ("internet browser", "__PREFERRED_BROWSER__", True),
    ("browser", "__PREFERRED_BROWSER__", True),
    ("ब्राउज़र", "__PREFERRED_BROWSER__", True),
    ("ब्राउजर", "__PREFERRED_BROWSER__", True),
)

_UNREGISTERED_KNOWN_APP_NAMES: dict[str, tuple[str, ...]] = {
    "blender": ("blender", "ब्लेंडर"),
    "photoshop": ("photoshop", "फ़ोटोशॉप", "फोटोशॉप"),
    "ms_word": ("ms word", "microsoft word", "वर्ड"),
    "visual_studio": ("visual studio",),
}

_SERVICE_NAMES: dict[str, tuple[str, ...]] = {
    "youtube": ("youtube", "यूट्यूब", "yt"),
    "google": ("google", "गूगल"),
}


@dataclass(frozen=True)
class VoiceAliasMatch:
    matched: bool
    canonical_id: str | None = None
    display_name: str | None = None
    raw_token: str = ""
    start_offset: int = -1
    end_offset: int = -1
    is_service: bool = False
    is_generic_browser: bool = False
    registered: bool = False
    fuzzy_candidates: tuple[str, ...] = ()
    ambiguous: bool = False


class VoiceAliasResolver:
    """Reuses ApplicationRegistry + AliasResolver cleanly without inventing app availability."""

    def __init__(
        self,
        *,
        app_registry: ApplicationRegistry | None = None,
        preferred_browser: str = "google_chrome",
    ) -> None:
        self._registry = app_registry or ApplicationRegistry()
        self._preferred_browser = (preferred_browser or "google_chrome").strip().lower()
        self._phase5 = AliasResolver(app_registry=self._registry, preferred_browser=self._preferred_browser)
        self._compiled_app_patterns = tuple(
            (
                re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)", re.IGNORECASE),
                alias,
                target,
                is_gen,
            )
            for alias, target, is_gen in sorted(
                VOICE_APP_PRONUNCIATION_ALIASES, key=lambda x: (-len(x[0]), x[0])
            )
        )

    @property
    def phase5_resolver(self) -> AliasResolver:
        return self._phase5

    def resolve_in_command(
        self,
        text: str,
        *,
        protected_ranges: tuple[tuple[int, int], ...] = (),
        allow_fuzzy_suggestions: bool = True,
    ) -> VoiceAliasMatch | None:
        """Scan ONLY unquoted non-literal command regions for app or web-service aliases."""
        # 1. Distinguish web services ('google', 'youtube') cleanly unless explicitly 'google chrome'
        # Check longest app alias matches first ('google chrome' > 'google').
        for pat, _al, raw_target, is_gen in self._compiled_app_patterns:
            for m in pat.finditer(text):
                if any(not (m.end() <= s or m.start() >= e) for s, e in protected_ranges):
                    continue
                target_id = self._preferred_browser if raw_target == "__PREFERRED_BROWSER__" else raw_target
                defn = self._registry.get(target_id)
                if defn is not None and defn.enabled:
                    return VoiceAliasMatch(
                        matched=True,
                        canonical_id=defn.app_id,
                        display_name=defn.display_name,
                        raw_token=text[m.start() : m.end()],
                        start_offset=m.start(),
                        end_offset=m.end(),
                        is_service=False,
                        is_generic_browser=is_gen,
                        registered=True,
                    )

        # 2. Check registered dynamic catalog aliases (e.g. if user registered Blender!)
        for defn in self._registry.list_applications():
            if not defn.enabled:
                continue
            for candidate in (defn.app_id, defn.display_name, *defn.aliases):
                c = candidate.strip()
                if not c:
                    continue
                m = re.search(rf"(?<!\w){re.escape(c)}(?!\w)", text, re.IGNORECASE)
                if m and not any(not (m.end() <= s or m.start() >= e) for s, e in protected_ranges):
                    return VoiceAliasMatch(
                        matched=True,
                        canonical_id=defn.app_id,
                        display_name=defn.display_name,
                        raw_token=text[m.start() : m.end()],
                        start_offset=m.start(),
                        end_offset=m.end(),
                        registered=True,
                    )

        # 3. Distinguish web services ('youtube' / 'google') separately from desktop applications
        for svc_id, aliases in _SERVICE_NAMES.items():
            for al in aliases:
                m = re.search(rf"(?<!\w){re.escape(al)}(?!\w)", text, re.IGNORECASE)
                if m and not any(not (m.end() <= s or m.start() >= e) for s, e in protected_ranges):
                    return VoiceAliasMatch(
                        matched=True,
                        canonical_id=svc_id,
                        display_name=svc_id.title(),
                        raw_token=text[m.start() : m.end()],
                        start_offset=m.start(),
                        end_offset=m.end(),
                        is_service=True,
                        registered=False,
                    )

        # 4. Known unregistered desktop apps (e.g., Blender if not installed/registered)
        for app_id, aliases in _UNREGISTERED_KNOWN_APP_NAMES.items():
            for al in aliases:
                m = re.search(rf"(?<!\w){re.escape(al)}(?!\w)", text, re.IGNORECASE)
                if m and not any(not (m.end() <= s or m.start() >= e) for s, e in protected_ranges):
                    return VoiceAliasMatch(
                        matched=True,
                        canonical_id=app_id,
                        display_name=app_id.replace("_", " ").title(),
                        raw_token=text[m.start() : m.end()],
                        start_offset=m.start(),
                        end_offset=m.end(),
                        is_service=False,
                        registered=False,
                    )

        # 5. Bounded fuzzy suggestion ONLY (never resolved=True / never auto-executes)
        if allow_fuzzy_suggestions:
            clean_words = [
                w
                for w in re.findall(r"[A-Za-z]{3,}", text)
                if w.lower() not in {"open", "launch", "start", "close", "kholo", "karo", "band", "jarvis"}
            ]
            pool = [a.app_id for a in self._registry.list_applications()] + [
                alias for alias, _t, _g in VOICE_APP_PRONUNCIATION_ALIASES if alias.isascii()
            ]
            for w in clean_words:
                close = difflib.get_close_matches(w.lower(), pool, n=2, cutoff=0.78)
                if close:
                    idx = text.lower().find(w.lower())
                    return VoiceAliasMatch(
                        matched=False,
                        canonical_id=None,
                        raw_token=w,
                        start_offset=idx,
                        end_offset=idx + len(w),
                        registered=False,
                        fuzzy_candidates=tuple(dict.fromkeys(close)),
                        ambiguous=True,
                    )
        return None
