"""Read-only diagnostic inspector for Phase 05 Part 5.2 local AI model, runtime, hardware, and budgets."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.local_model.asset_manager import build_asset_plan  # noqa: E402
from jarvis_lite.brain.local_model.compatibility import check_cpu_compatibility  # noqa: E402
from jarvis_lite.brain.local_model.inference_service import LocalModelService  # noqa: E402
from jarvis_lite.brain.local_model.manifest import load_manifest  # noqa: E402
from jarvis_lite.brain.local_model.resource_policy import (  # noqa: E402
    evaluate_model_resource_admission,
    resolve_cpu_profile,
)
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402


def inspect_snapshot(
    *,
    project_root: Path | None = None,
    verify: bool = False,
) -> dict[str, Any]:
    root = (project_root or resolve_project_root()).resolve()
    cm = ConfigurationManager(project_root=root)
    snap = cm.load()
    cfg = snap.config
    svc = LocalModelService(config=cfg, project_root=root, effective_profile=snap.effective_profile)
    status = svc.inspect_status(verify_assets=verify)
    mpath = Path(cfg.ai.manifest_path)
    if not mpath.is_absolute():
        mpath = (root / mpath).resolve()
    manifest = load_manifest(mpath)
    plan = build_asset_plan(project_root=root, manifest=manifest)
    cpu_compat = check_cpu_compatibility(project_root=root, gpu_layers=cfg.ai.runtime.gpu_layers)
    prof = resolve_cpu_profile(
        cfg,
        effective_profile=snap.effective_profile,
        physical_cores=cpu_compat.physical_cores,
    )
    try:
        dec = evaluate_model_resource_admission(cfg, prof)
        res_admission = dec.to_dict() if hasattr(dec, "to_dict") else {"admitted": getattr(dec, "admitted", True), "decision": str(dec)}
    except Exception as exc:  # noqa: BLE001
        res_admission = {"admitted": False, "reason": str(exc)}
    return {
        "schema_version": 1,
        "model_id": manifest.model_id,
        "effective_profile": snap.effective_profile,
        "status": status,
        "manifest": manifest.to_dict(),
        "asset_plan": plan.to_dict(),
        "cpu_compatibility": cpu_compat.to_dict(),
        "profile_budget": prof.to_dict(),
        "resource_admission": res_admission,
        "limits": {
            "host": cfg.ai.runtime.host,
            "managed_process": cfg.ai.runtime.managed_process,
            "gpu_layers": cfg.ai.runtime.gpu_layers,
            "threads": prof.threads,
            "context_tokens": prof.context_tokens,
            "max_output_tokens": cfg.ai.generation.max_output_tokens,
            "idle_unload_seconds": cfg.ai.runtime.idle_unload_seconds,
            "model_preview_only": cfg.ai.model_preview_only,
            "automatic_action_execution": cfg.ai.automatic_action_execution,
            "offline_only": cfg.ai.offline_only,
            "lazy_load": cfg.ai.lazy_load,
        },
        "note": "Read-only inspection; model weights and server process were not loaded.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect JARVIS Lite local Qwen2.5-0.5B / llama.cpp state.")
    parser.add_argument("--status", action="store_true", help="Show local model status summary.")
    parser.add_argument("--assets", action="store_true", help="Inspect asset verification and storage plan.")
    parser.add_argument("--manifest", action="store_true", help="Show trusted manifest entries.")
    parser.add_argument("--runtime", action="store_true", help="Inspect runtime discovery details.")
    parser.add_argument("--hardware", action="store_true", help="Inspect CPU instruction set compatibility.")
    parser.add_argument("--resources", action="store_true", help="Inspect RAM/CPU resource admission state.")
    parser.add_argument("--limits", action="store_true", help="Inspect active safety and generation limits.")
    parser.add_argument("--verify", action="store_true", help="Run full SHA-256 verification on existing files.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    data = inspect_snapshot(verify=args.verify)

    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0

    if args.manifest:
        print(json.dumps(data["manifest"], indent=2))
        return 0
    if args.assets:
        print(json.dumps({"asset_plan": data["asset_plan"], "assets": data["status"]["assets"]}, indent=2))
        return 0
    if args.runtime:
        print(json.dumps(data["status"]["runtime"], indent=2))
        return 0
    if args.hardware:
        print(json.dumps(data["cpu_compatibility"], indent=2))
        return 0
    if args.resources:
        print(json.dumps({"resource_admission": data["resource_admission"], "profile": data["profile_budget"]}, indent=2))
        return 0
    if args.limits:
        print(json.dumps(data["limits"], indent=2))
        return 0

    st = data["status"]
    flags = st["flags"]
    print(f"Model ID        : {data['model_id']}")
    print(f"Lifecycle State : {st['state']}")
    print(f"Flags           : IMPLEMENTED={flags['IMPLEMENTED']} CONFIGURED={flags['CONFIGURED']} AVAILABLE={flags['AVAILABLE']} READY={flags['READY']} OPERATIONALLY_VERIFIED={flags['OPERATIONALLY_VERIFIED']}")
    print(f"Profile         : {data['effective_profile']} (threads={data['profile_budget']['threads']}, ctx={data['profile_budget']['context_tokens']})")
    print(f"Missing Assets  : {data['asset_plan']['missing_assets']}")
    print(f"Free Disk Space : {data['asset_plan']['free_disk_bytes'] / (1024**3):.2f} GiB")
    print(f"Note            : {data['note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
