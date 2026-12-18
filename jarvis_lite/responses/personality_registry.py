"""PersonalityRegistry & PersonalizationManager (presets, addressing, verbosity, & speed)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from jarvis_lite.responses.models import PersonalityPreset

_UNSAFE_ADDR_RE = re.compile(r"[\x00-\x1f\x7f<>]")

SPEECH_SPEED_PRESETS: dict[str, float] = {
    "slow": 0.85,
    "relaxed": 0.95,
    "natural": 1.00,
    "responsive": 1.10,
    "fast": 1.20,
}


class PersonalityRegistry:
    """Loads reviewed built-in personality presets and rejects unknown identifiers."""

    def __init__(self, *, presets_path: Path) -> None:
        self._presets_path = Path(presets_path).resolve()
        self._presets: dict[str, PersonalityPreset] = {}
        self._default_preset: str = "classic_jarvis"
        self.reload()

    def reload(self) -> None:
        if not self._presets_path.is_file():
            raise ValueError(f"Personalities file missing: {self._presets_path}")
        raw = json.loads(self._presets_path.read_text(encoding="utf-8"))
        loaded: dict[str, PersonalityPreset] = {}
        for item in raw.get("presets", []):
            p = PersonalityPreset(
                preset_id=str(item["preset_id"]).strip().lower(),
                display_name=str(item["display_name"]).strip(),
                description=str(item["description"]).strip(),
                default_addressing_style=str(item.get("default_addressing_style", "sir")).strip().lower(),
                uses_acknowledgements=bool(item.get("uses_acknowledgements", True)),
                supports_variation=bool(item.get("supports_variation", True)),
                formality=str(item.get("formality", "polite_formal")),
                verbosity_default=str(item.get("verbosity_default", "balanced")),
            )
            loaded[p.preset_id] = p
        if not loaded:
            raise ValueError("Personalities configuration contains no presets.")
        self._default_preset = str(raw.get("default_preset", "classic_jarvis")).strip().lower()
        self._presets = loaded

    @property
    def default_preset_id(self) -> str:
        return self._default_preset

    def list_presets(self) -> list[PersonalityPreset]:
        return list(self._presets.values())

    def get(self, preset_id: str) -> PersonalityPreset:
        pid = (preset_id or "").strip().lower()
        aliases = {"classic": "classic_jarvis"}
        pid = aliases.get(pid, pid)
        if pid not in self._presets:
            raise ValueError(f"Unknown personality preset '{preset_id}'.")
        return self._presets[pid]


def validate_custom_address(custom_address: str) -> str:
    clean = (custom_address or "").strip()
    if len(clean) > 40:
        raise ValueError("Custom addressing name must be at most 40 characters.")
    if _UNSAFE_ADDR_RE.search(clean):
        raise ValueError("Custom addressing contains forbidden control or markup characters.")
    return clean


def resolve_address_tokens(
    *,
    personality: PersonalityPreset,
    addressing_style: str,
    custom_address: str,
    locale: str,
) -> tuple[str, str]:
    """Return (addr_lead, addr_comma) formatted cleanly for the personality & locale."""
    if personality.preset_id in {"minimal", "professional"}:
        return "", ""

    style = (addressing_style or personality.default_addressing_style).strip().lower()
    if style == "none":
        return "", ""

    is_hi_script = locale == "hi"
    if style == "sir":
        tok = "सर" if is_hi_script else "sir"
        cap = "सर" if is_hi_script else "Sir"
    elif style == "maam":
        tok = "मैम" if is_hi_script else "ma'am"
        cap = "मैम" if is_hi_script else "Ma'am"
    elif style in {"name", "custom"}:
        clean = validate_custom_address(custom_address)
        if not clean:
            return "", ""
        tok = clean
        cap = clean
    else:
        raise ValueError(f"Unsupported addressing style '{addressing_style}'.")

    return f"{cap}, ", f", {tok}"


def resolve_speech_speed(value: str | float) -> float:
    """Resolve speed preset name or numeric multiplier strictly within [0.5, 2.0]."""
    if isinstance(value, str):
        key = value.strip().lower()
        if key in SPEECH_SPEED_PRESETS:
            return SPEECH_SPEED_PRESETS[key]
        spd = float(key)
    else:
        spd = float(value)
    if not (0.5 <= spd <= 2.0):
        raise ValueError(f"Speech speed {spd} out of allowed bounds [0.5, 2.0].")
    return round(spd, 2)


def map_kokoro_speed_to_sapi_rate(speed: float) -> int:
    """Approximate non-linear Kokoro speed multiplier into Windows SAPI integer Rate (-10..10)."""
    # SAPI Rate 0 ~ 1.0x; +1..+4 ~ faster; -1..-4 ~ slower (not strictly linear)
    delta = (float(speed) - 1.0) * 10.0
    return max(-10, min(10, int(round(delta))))
