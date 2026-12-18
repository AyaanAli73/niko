"""Inspect Part 7.3 personalities, effective personalization, & available voices (read-only)."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.responses import ResponseService
from jarvis_lite.voice.synthesis import collect_tts_diagnostics
from jarvis_lite.voice.synthesis.voice_registry import VoicePresetRegistry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect JARVIS personality presets & preferences.")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--effective", action="store_true")
    parser.add_argument("--voices", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    svc = ResponseService(config=cfg, project_root=root)
    p = cfg.personality
    t = cfg.voice.tts
    payload: dict[str, object] = {
        "effective": {
            "enabled": p.enabled,
            "assistant_name": p.assistant_name,
            "preset": p.preset,
            "language": p.language,
            "addressing_style": p.addressing_style,
            "verbosity": p.verbosity,
            "speech_speed": t.speed,
            "english_preset": t.english_preset,
            "hindi_preset": t.hindi_preset,
            "tts_enabled": t.enabled,
            "preserve_verified_facts": p.interaction.preserve_verified_facts,
            "allow_model_rewriting": p.interaction.allow_model_rewriting_of_action_results,
        }
    }
    if args.list or not (args.status or args.effective or args.voices):
        payload["presets"] = [pr.to_dict() for pr in svc.personalities.list_presets()]
    if args.voices:
        vreg = VoicePresetRegistry(presets_path=(root / t.kokoro.presets_path).resolve())
        diag = collect_tts_diagnostics(config=cfg, project_root=root, deep_hash_verify=False)
        payload["voice_presets"] = [v.to_dict() for v in vreg.list_presets()]
        payload["sapi_voices"] = diag["sapi"]["voices"]

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        eff = payload["effective"]
        print(f"Personality: {eff['preset']} | lang={eff['language']} | addr={eff['addressing_style']} | verbosity={eff['verbosity']} | speed={eff['speech_speed']}")  # type: ignore[index]
        for pr in payload.get("presets", []):  # type: ignore[attr-defined]
            print(f"  - {pr['preset_id']}: {pr['display_name']} ({pr['formality']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
