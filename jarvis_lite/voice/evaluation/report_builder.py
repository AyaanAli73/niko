"""Canonical Phase 06 Part 6.5 readiness & evaluation report builder (Section 33 schema)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.project_info import APP_NAME, VERSION
from jarvis_lite.voice.recognition.provider_registry import SpeechProviderRegistry


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_source_and_config_fingerprints(
    *,
    config: JarvisConfig,
    project_root: Path,
) -> dict[str, str]:
    root = Path(project_root).resolve()
    src_hasher = hashlib.sha256()
    voice_root = (root / "jarvis_lite" / "voice").resolve()
    for fp in sorted(voice_root.rglob("*.py")):
        src_hasher.update(fp.relative_to(root).as_posix().encode("utf-8"))
        src_hasher.update(fp.read_bytes())

    cfg_path = (root / "config" / "config.toml").resolve()
    cfg_fp = _sha256_bytes(cfg_path.read_bytes()) if cfg_path.is_file() else "no_config_toml"

    asset_hasher = hashlib.sha256()
    for rel in (
        "models/stt/manifest.local.json",
        "models/stt/vosk/manifest.local.json",
        "models/wakeword/manifest.local.json",
    ):
        ap = (root / rel).resolve()
        if ap.is_file():
            asset_hasher.update(rel.encode("utf-8"))
            asset_hasher.update(ap.read_bytes())

    return {
        "source_fingerprint": src_hasher.hexdigest()[:16],
        "configuration_fingerprint": cfg_fp[:16],
        "model_and_runtime_fingerprints": asset_hasher.hexdigest()[:16] if asset_hasher.digest() else "none",
    }


def build_phase_06_readiness_report(
    *,
    config: JarvisConfig,
    project_root: Path,
    registry: SpeechProviderRegistry,
    quiet_eval: dict[str, Any],
    noisy_eval: dict[str, Any],
    critical_token_metrics: dict[str, Any],
    wakeword_metrics: dict[str, Any],
    resource_measurements: dict[str, Any],
    actual_execution_verification: dict[str, Any],
    security_results: dict[str, Any],
    original_checkpoint_results: dict[str, Any],
    mandatory_tests_passed: bool,
) -> dict[str, Any]:
    """Assemble strictly honest Section 33 Phase 06 Final Quality Gate report."""
    descs = registry.list_providers()
    enabled_providers = [d.provider_id for d in descs if d.enabled]
    disabled_providers = [d.provider_id for d in descs if not d.enabled]
    whisper_desc = next((d for d in descs if d.provider_id == "whisper_cpp"), None)

    quiet_ok = quiet_eval.get("status") == "COMPLETED" and int(quiet_eval.get("applicable_samples", 0)) >= 10
    noisy_ok = noisy_eval.get("status") == "COMPLETED" and int(noisy_eval.get("applicable_samples", 0)) >= 10

    blockers: list[str] = []
    warnings: list[str] = []
    pending: list[str] = []

    if not mandatory_tests_passed or not security_results.get("all_passed", False):
        blockers.append("Mandatory automated voice/security test gate failed.")
    if whisper_desc is None or not whisper_desc.asset_verified:
        blockers.append("Mandatory multilingual Whisper Tiny + whisper.cpp assets not verified.")

    if not quiet_ok:
        pending.append("10-command quiet-room human bilingual Whisper evaluation not yet recorded (VERIFICATION_PENDING).")
    if not noisy_ok:
        pending.append("10-command background-noise human bilingual Whisper evaluation not yet recorded (VERIFICATION_PENDING).")
    if wakeword_metrics.get("status") in {"NOT_APPLICABLE", "DISABLED", "VERIFICATION_PENDING"}:
        if config.voice.wakeword.enabled:
            pending.append("Opt-in wake-word representative 30-positive / 2h-negative evaluation pending.")
        else:
            warnings.append("Optional openWakeWord wake listening is disabled (push-to-talk remains active default).")

    if any(p.startswith("vosk_") and not d.enabled for p, d in ((x.provider_id, x) for x in descs)):
        warnings.append("Optional Vosk single-language providers are disabled / not installed; Whisper multilingual path active.")

    if blockers:
        overall = "NOT_READY"
    elif pending:
        overall = "VERIFICATION_PENDING"
    elif warnings:
        overall = "READY_WITH_WARNINGS"
    else:
        overall = "READY"

    phase_06_complete = overall in {"READY", "READY_WITH_WARNINGS"} and quiet_ok and noisy_ok
    fps = compute_source_and_config_fingerprints(config=config, project_root=project_root)

    return {
        "schema_version": "1.0",
        "project": APP_NAME,
        "version": VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "phase": "Phase 06 — Offline Speech Recognition (Part 6.5 Final Gate)",
        "overall_status": overall,
        "phase_06_complete": phase_06_complete,
        "phase_07_ready": phase_06_complete,
        "core_voice_status": whisper_desc.state.value if whisper_desc else "MISSING",
        "enabled_providers": enabled_providers,
        "disabled_providers": disabled_providers,
        "wakeword_status": wakeword_metrics.get("status", "DISABLED"),
        "privacy_status": {
            "default_activation_mode": "push_to_talk",
            "continuous_listening_locked_default": not config.voice.capture.continuous_listening,
            "save_audio_locked_false": not config.voice.capture.save_audio and not config.voice.stt.privacy.save_audio,
            "save_transcripts_locked_false": not config.voice.routing.save_transcripts,
            "save_ambient_audio_locked_false": not config.voice.wakeword.save_ambient_audio,
            "automatic_downloads_locked_false": (
                not config.voice.stt.automatic_downloads
                and not config.voice.vosk.automatic_downloads
                and not config.voice.wakeword.automatic_downloads
            ),
            "voice_confirmation_bypass_blocked": not config.voice.routing.allow_voice_confirmation_for_mutations,
        },
        "quiet_room_evaluation": quiet_eval,
        "noisy_environment_evaluation": noisy_eval,
        "critical_token_metrics": critical_token_metrics,
        "wakeword_metrics": wakeword_metrics,
        "resource_measurements": resource_measurements,
        "actual_execution_verification": actual_execution_verification,
        "security_results": security_results,
        "original_checkpoint_results": original_checkpoint_results,
        "blockers": blockers,
        "warnings": warnings,
        "pending_verification": pending,
        **fps,
    }


def save_readiness_report(report: dict[str, Any], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
