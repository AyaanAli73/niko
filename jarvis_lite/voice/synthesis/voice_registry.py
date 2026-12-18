"""Immutable VoicePreset registry enforcing trusted voice-language mapping."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from jarvis_lite.voice.synthesis.errors import TtsError


@dataclass(frozen=True)
class VoicePreset:
    preset_id: str
    display_name: str
    provider_id: str
    voice_id: str
    language: str
    kokoro_lang_code: str
    speed: float = 1.0
    provisional: bool = True
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class VoicePresetRegistry:
    """Loads reviewed voice presets cleanly without granting executable path authority."""

    def __init__(self, *, presets_path: Path) -> None:
        self._presets_path = Path(presets_path).resolve()
        self._presets: dict[str, VoicePreset] = {}
        self._default_en: str = "jarvis_classic"
        self._default_hi: str = "jarvis_hindi"
        self.reload()

    def reload(self) -> None:
        if not self._presets_path.is_file():
            raise TtsError("TTS_ASSETS_MISSING", f"Voice presets file missing: {self._presets_path}")
        raw = json.loads(self._presets_path.read_text(encoding="utf-8"))
        self._default_en = str(raw.get("default_english_preset", "jarvis_classic"))
        self._default_hi = str(raw.get("default_hindi_preset", "jarvis_hindi"))
        loaded: dict[str, VoicePreset] = {}
        for item in raw.get("presets", []):
            p = VoicePreset(
                preset_id=str(item["preset_id"]),
                display_name=str(item["display_name"]),
                provider_id=str(item["provider_id"]),
                voice_id=str(item["voice_id"]),
                language=str(item["language"]),
                kokoro_lang_code=str(item.get("kokoro_lang_code", "")),
                speed=float(item.get("speed", 1.0)),
                provisional=bool(item.get("provisional", True)),
                notes=str(item.get("notes", "")),
            )
            loaded[p.preset_id] = p
        self._presets = loaded

    def list_presets(self, *, language_filter: str | None = None) -> list[VoicePreset]:
        out = list(self._presets.values())
        if language_filter:
            lf = language_filter.strip().lower()
            out = [p for p in out if lf in p.language.lower()]
        return out

    def get(self, preset_id: str) -> VoicePreset:
        pid = preset_id.strip()
        if pid not in self._presets:
            raise TtsError("TTS_VOICE_MISMATCH", f"Unknown voice preset '{preset_id}'.")
        return self._presets[pid]

    def resolve_for_request(
        self,
        *,
        language: str,
        preset_id: str = "",
        voice_id: str = "",
        preferred_provider: str = "kokoro_onnx",
    ) -> VoicePreset:
        lang_low = language.strip().lower()
        want_hi = lang_low.startswith("hi")

        if preset_id.strip():
            preset = self.get(preset_id)
            p_is_hi = preset.language.lower().startswith("hi")
            if p_is_hi != want_hi:
                raise TtsError(
                    "TTS_VOICE_MISMATCH",
                    f"Preset '{preset.preset_id}' ({preset.language}) is incompatible with requested language '{language}'.",
                )
            return preset

        if voice_id.strip():
            for p in self._presets.values():
                if p.voice_id == voice_id.strip():
                    p_is_hi = p.language.lower().startswith("hi")
                    if p_is_hi != want_hi:
                        raise TtsError(
                            "TTS_VOICE_MISMATCH",
                            f"Voice '{voice_id}' ({p.language}) cannot synthesize requested language '{language}'.",
                        )
                    return p
            raise TtsError("TTS_VOICE_MISMATCH", f"Voice ID '{voice_id}' not found in reviewed voice registry.")

        if preferred_provider == "windows_sapi" and not want_hi and "sapi_en_desktop" in self._presets:
            return self._presets["sapi_en_desktop"]

        default_pid = self._default_hi if want_hi else self._default_en
        return self.get(default_pid)
