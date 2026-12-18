"""Read-only diagnostics for Part 6.3 offline speech recognition (no downloads, no mic, no subprocess launch)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.compatibility import check_cpu_compatibility
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.recognition.asset_manager import (
    load_speech_manifest,
    load_stt_local_receipt,
    plan_stt_asset_preparation,
    verify_stt_assets,
)
from jarvis_lite.voice.recognition.language_policy import ALLOWED_STT_LANGUAGES, LANGUAGE_LABELS
from jarvis_lite.voice.recognition.provider_registry import SpeechProviderRegistry


def collect_stt_providers_diagnostics(
    *,
    config: JarvisConfig,
    project_root: Path,
) -> dict[str, Any]:
    """Inspect all registered speech providers (Whisper & optional Vosk) read-only."""
    reg = SpeechProviderRegistry(config=config, project_root=project_root)
    return reg.summary()


def collect_stt_diagnostics(
    *,
    config: JarvisConfig,
    project_root: Path,
    budget_manager: ResourceBudgetManager | None = None,
    deep_hash_verify: bool = False,
) -> dict[str, Any]:
    """Return read-only health, asset verification, CPU, privacy, and resource diagnostics."""
    stt = config.voice.stt
    cpu_chk = check_cpu_compatibility()
    manifest_path = (project_root / stt.manifest_path).resolve()
    manifest_info: dict[str, Any] = {"present": manifest_path.exists(), "path": str(manifest_path)}
    est_ram_mb = 260.0
    try:
        m = load_speech_manifest(manifest_path)
        est_ram_mb = float(m.runtime.estimated_ram_mb)
        spec = m.models.get(stt.model_id)
        manifest_info.update(
            {
                "schema_version": m.schema_version,
                "default_model_id": m.default_model_id,
                "runtime_release": m.runtime.runtime_release,
                "selected_model_multilingual": bool(spec.multilingual) if spec else False,
                "selected_model_filename": spec.filename if spec else None,
            }
        )
    except Exception as exc:  # noqa: BLE001
        manifest_info["error"] = str(exc)

    ver = verify_stt_assets(config=stt, project_root=project_root, deep_hash_verify=deep_hash_verify)
    plan = plan_stt_asset_preparation(config=stt, project_root=project_root)

    rec_path = (project_root / stt.local_receipt_path).resolve()
    receipt = load_stt_local_receipt(rec_path)

    adm_dict: dict[str, Any] | None = None
    if budget_manager is not None:
        adm = budget_manager.evaluate_operation(
            "speech_recognition",
            estimated_ram_mb=est_ram_mb,
            requested_threads=stt.threads,
        )
        adm_dict = {
            "decision": adm.decision,
            "reasons": list(adm.reasons),
            "warnings": [],
        }

    if not stt.enabled:
        overall_status = "DISABLED"
    elif ver.verified and cpu_chk.compatible and (adm_dict is None or adm_dict["decision"] != "REJECTED"):
        overall_status = "HEALTHY"
    else:
        overall_status = "WARNING" if ver.model_verified or ver.runtime_verified else "NOT_CONFIGURED"

    return {
        "component": "speech_recognition",
        "overall_status": overall_status,
        "enabled": stt.enabled,
        "provider_id": "whisper_cpp" if stt.enabled else "disabled",
        "model_id": stt.model_id,
        "language": stt.language,
        "supported_languages": {k: LANGUAGE_LABELS[k] for k in sorted(ALLOWED_STT_LANGUAGES)},
        "threads": stt.threads,
        "use_gpu": stt.use_gpu,
        "translate": stt.translate,
        "preview_only": stt.preview_only,
        "persistent_worker": stt.persistent_worker,
        "max_concurrent_requests": stt.maximum_concurrent_requests,
        "cpu": {
            "compatible": cpu_chk.compatible,
            "features": [
                name
                for name, flag in (
                    ("SSE4.2", cpu_chk.sse42_supported),
                    ("AVX", cpu_chk.avx_supported),
                    ("AVX2", cpu_chk.avx2_supported),
                )
                if flag
            ],
            "recommended_variant": cpu_chk.recommended_runtime_variant,
            "issues": list(cpu_chk.issues),
            "warnings": list(cpu_chk.warnings),
        },
        "manifest": manifest_info,
        "verification": ver.to_dict(),
        "preparation_plan": plan.to_dict(),
        "local_receipt": receipt.to_dict() if receipt else None,
        "resource_admission": adm_dict,
        "privacy_locks": {
            "save_audio": stt.privacy.save_audio,
            "save_transcripts": stt.privacy.save_transcripts,
            "log_raw_transcript": stt.privacy.log_raw_transcript,
            "allow_temporary_wav": stt.privacy.allow_temporary_wav,
            "cleanup_temporary_files": stt.privacy.cleanup_temporary_files,
            "automatic_downloads": stt.automatic_downloads,
            "cloud_fallback": stt.cloud_fallback,
            "automatic_action_execution": stt.quality.automatic_action_execution,
        },
        "provider_registry": collect_stt_providers_diagnostics(
            config=config, project_root=project_root
        ),
    }
