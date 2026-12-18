"""Read-only diagnostics for Part 6.5 optional wake-word subsystem (never activates microphone)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.wakeword.asset_manager import (
    plan_wakeword_preparation,
    verify_wakeword_assets,
)
from jarvis_lite.voice.wakeword.openwakeword_backend import probe_openwakeword_dependencies
from jarvis_lite.voice.wakeword.resource_policy import evaluate_wake_resource_admission


def collect_wakeword_diagnostics(
    *,
    config: JarvisConfig,
    project_root: Path,
    budget_manager: ResourceBudgetManager | None = None,
    deep_hash_verify: bool = False,
) -> dict[str, Any]:
    """Return read-only wake-word dependency, asset, license, resource, and privacy posture."""
    wcfg = config.voice.wakeword
    installed, compat, dep_note = probe_openwakeword_dependencies()
    ver = verify_wakeword_assets(
        config=wcfg,
        project_root=project_root,
        deep_hash_verify=deep_hash_verify,
    )
    plan = plan_wakeword_preparation(config=wcfg, project_root=project_root)

    res_adm = None
    if budget_manager is not None:
        d = evaluate_wake_resource_admission(config=config, budget_manager=budget_manager)
        res_adm = {"admitted": d.admitted, "reason": d.reason, "profile": d.profile}

    if not wcfg.enabled:
        status = "DISABLED"
    elif not installed or not compat:
        status = "DEPENDENCY_MISSING" if not installed else "INCOMPATIBLE"
    elif not ver.verified:
        status = "ASSETS_MISSING"
    elif res_adm and not res_adm["admitted"]:
        status = "RESOURCE_BLOCKED"
    else:
        status = "HEALTHY"

    return {
        "component": "voice_wakeword",
        "overall_status": status,
        "enabled": wcfg.enabled,
        "default_activation_mode": "push_to_talk",
        "provider": wcfg.provider,
        "phrase": wcfg.phrase,
        "inference_backend": wcfg.inference_backend,
        "use_gpu": wcfg.use_gpu,
        "dependencies": {
            "installed": installed,
            "compatible": compat,
            "note": dep_note,
        },
        "verification": ver.to_dict(),
        "preparation_plan": plan.to_dict(),
        "resource_admission": res_adm,
        "policies": {
            "threshold": wcfg.threshold,
            "consecutive_detection_frames": wcfg.consecutive_detection_frames,
            "cooldown_seconds": wcfg.cooldown_seconds,
            "command_start_timeout_seconds": wcfg.command_start_timeout_seconds,
            "pre_roll_ms": wcfg.pre_roll_ms,
            "maximum_command_seconds": wcfg.maximum_command_seconds,
            "enable_on_application_startup": wcfg.enable_on_application_startup,
            "save_ambient_audio": wcfg.save_ambient_audio,
            "treat_wake_as_auth": wcfg.treat_wake_as_auth,
            "allow_direct_tool_execution": wcfg.allow_direct_tool_execution,
            "suspend_during_recognition": wcfg.suspend_during_recognition,
            "suspend_during_playback": wcfg.suspend_during_playback,
        },
    }
