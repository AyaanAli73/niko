"""Read-only diagnostics for Part 7.1 offline TTS (never loads models, plays audio, or downloads)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.synthesis.asset_manager import (
    plan_tts_asset_preparation,
    verify_tts_assets,
)
from jarvis_lite.voice.synthesis.onnx_session import probe_onnxruntime_tts_dependencies
from jarvis_lite.voice.synthesis.phonemizer import probe_phonemizer_dependencies
from jarvis_lite.voice.synthesis.provider_registry import TtsProviderRegistry
from jarvis_lite.voice.synthesis.sapi_provider import probe_sapi_availability


def collect_tts_diagnostics(
    *,
    config: JarvisConfig,
    project_root: Path,
    deep_hash_verify: bool = False,
) -> dict[str, Any]:
    """Inspect Kokoro ONNX, phonemizers, SAPI voices, output audio devices, and privacy locks safely."""
    tts = config.voice.tts
    ort_ok, ort_compat, ort_note = probe_onnxruntime_tts_dependencies()
    ph_ok, ph_compat, ph_note = probe_phonemizer_dependencies()
    sapi_ok, sapi_voices, sapi_note = probe_sapi_availability()
    ver = verify_tts_assets(
        config=tts.kokoro,
        project_root=project_root,
        deep_hash_verify=deep_hash_verify,
    )
    plan = plan_tts_asset_preparation(config=tts.kokoro, project_root=project_root)
    reg = TtsProviderRegistry(config=config, project_root=project_root).summary()
    norm_info: dict[str, Any] = {}
    try:
        from jarvis_lite.voice.text_normalization.pronunciation_lexicon import (
            load_pronunciation_lexicons,
        )
        from jarvis_lite.voice.text_normalization.roman_hindi import RomanHindiConverter

        lex = load_pronunciation_lexicons(
            config=tts.pronunciation,
            project_root=project_root,
            fail_on_invalid_overrides=False,
        )
        rh = RomanHindiConverter.from_json_file((Path(project_root) / tts.pronunciation.roman_hindi_path).resolve())
        norm_info = {
            "enabled": tts.normalization.enabled,
            "language": tts.normalization.language,
            "numeric_style": tts.normalization.numeric_style,
            "english_number_style": tts.normalization.english_number_style,
            "code_switching_strategy": tts.code_switching.strategy,
            "lexicon_revision": lex.revision,
            "lexicon_entries_count": len(lex.entries),
            "app_registry_brands_count": len(lex.app_registry_brands),
            "roman_hindi_revision": rh.revision,
            "unknown_phoneme_policy": tts.pronunciation.unknown_phoneme_policy,
            "preserve_sensitive_values": tts.pronunciation.preserve_sensitive_values,
            "allow_external_translation": tts.normalization.allow_external_translation,
            "allow_model_rewriting": tts.normalization.allow_model_rewriting,
            "hindi_0_99_supported": True,
        }
    except Exception as exc:  # noqa: BLE001
        norm_info = {"enabled": tts.normalization.enabled, "error": str(exc)}

    # Read-only sounddevice output check
    output_devices: list[dict[str, Any]] = []
    try:
        import sounddevice as sd  # type: ignore[import-untyped]

        for idx, dev in enumerate(sd.query_devices()):
            if int(dev.get("max_output_channels", 0)) > 0:
                output_devices.append(
                    {
                        "index": idx,
                        "name": str(dev.get("name", "")),
                        "channels": int(dev.get("max_output_channels", 0)),
                        "default_samplerate": float(dev.get("default_samplerate", 0.0)),
                    }
                )
    except Exception:  # noqa: BLE001
        pass

    kokoro_ready = bool(ort_ok and ort_compat and ph_ok and ph_compat and ver.verified)
    if not tts.enabled:
        overall = "DISABLED"
    elif kokoro_ready:
        overall = "HEALTHY"
    elif sapi_ok and sapi_voices:
        overall = "WARNING"  # Fallback SAPI ready while Kokoro neural assets/deps absent
    else:
        overall = "NOT_CONFIGURED"

    return {
        "component": "voice_tts",
        "overall_status": overall,
        "enabled": tts.enabled,
        "configured_provider_mode": tts.provider,
        "default_language": tts.default_language,
        "kokoro_adapter_decision": "Direct ONNX Runtime adapter (kokoro-onnx 0.6.1 excludes Python 3.14 via <3.14).",
        "dependencies": {
            "onnxruntime_and_numpy": {"installed": ort_ok, "compatible": ort_compat, "note": ort_note},
            "phonemizer_and_espeak": {"installed": ph_ok, "compatible": ph_compat, "note": ph_note},
        },
        "verification": ver.to_dict(),
        "preparation_plan": plan.to_dict(),
        "sapi": {
            "available": sapi_ok,
            "voice_count": len(sapi_voices),
            "voices": [v.to_dict() for v in sapi_voices],
            "hindi_voice_installed": any(v.is_hindi for v in sapi_voices),
            "note": sapi_note,
        },
        "output_devices_count": len(output_devices),
        "output_devices": output_devices[:10],
        "providers": reg,
        "normalization": norm_info,
        "queue": {
            "enabled": tts.queue.enabled,
            "asynchronous": tts.queue.asynchronous,
            "maximum_pending_jobs": tts.queue.maximum_pending_jobs,
            "maximum_chunks_per_job": tts.queue.maximum_chunks_per_job,
            "prefetch_chunks": tts.queue.prefetch_chunks,
            "maximum_ready_chunks": tts.queue.maximum_ready_chunks,
            "maximum_ready_audio_bytes": tts.queue.maximum_ready_audio_bytes,
            "audio_coordination_mode": config.voice.audio_coordination.mode,
        },
        "cache": {
            "memory_enabled": tts.cache.memory_enabled,
            "memory_max_entries": tts.cache.memory_max_entries,
            "memory_max_bytes": tts.cache.memory_max_bytes,
            "disk_enabled": tts.cache.disk_enabled,
            "disk_directory": tts.cache.disk_directory,
            "disk_max_bytes": tts.cache.disk_max_bytes,
            "static_phrases_only": tts.cache.static_phrases_only,
            "prewarm_on_startup": tts.cache.prewarm_on_startup,
        },
        "privacy_locks": {
            "automatic_downloads": tts.automatic_downloads,
            "cloud_fallback": tts.cloud_fallback,
            "save_audio": tts.save_audio,
            "log_speech_text": tts.log_speech_text,
            "allow_ssml_or_xml": tts.allow_ssml_or_xml,
            "suspend_recognition": tts.playback.suspend_recognition,
            "suspend_wakeword": tts.playback.suspend_wakeword,
            "modify_system_volume": tts.playback.modify_system_volume,
        },
    }
