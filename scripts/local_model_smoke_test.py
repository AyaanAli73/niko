"""20-step controlled real-model verification and cleanup smoke test for Phase 05 Part 5.2."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.local_model.inference_service import LocalModelService  # noqa: E402
from jarvis_lite.brain.local_model.models import GenerationMode, InferenceRequest  # noqa: E402
from jarvis_lite.brain.router import BrainRouter  # noqa: E402
from jarvis_lite.commands.handlers import register_builtin_commands  # noqa: E402
from jarvis_lite.commands.registry import CommandRegistry  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402


def _find_managed_server_pids(runtime_dir: Path) -> list[int]:
    import psutil

    target_dir = runtime_dir.resolve()
    pids: list[int] = []
    for p in psutil.process_iter(["pid", "exe"]):
        try:
            exe = p.info.get("exe")
            if exe and Path(exe).resolve().is_relative_to(target_dir):
                pids.append(int(p.info["pid"]))
        except Exception:  # noqa: BLE001
            continue
    return pids


def run_smoke_test(*, enable_in_memory: bool = True) -> dict[str, Any]:
    root = resolve_project_root()
    cm = ConfigurationManager(project_root=root)
    overrides = {"ai": {"enabled": True}} if enable_in_memory else None
    snap = cm.load(runtime_overrides=overrides)
    cfg = snap.config
    svc = LocalModelService(config=cfg, project_root=root, effective_profile=snap.effective_profile)
    status = svc.inspect_status(verify_assets=True)
    flags = status.get("flags", {})

    if not flags.get("AVAILABLE"):
        return {
            "status": "SKIPPED_ASSETS_MISSING",
            "operationally_verified": False,
            "reason": "Verified GGUF model and/or llama-server runtime are not present locally.",
            "flags": flags,
        }

    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    creg = CommandRegistry()
    register_builtin_commands(creg)
    router = BrainRouter(tool_registry=treg, command_registry=creg, config=cfg, project_root=root, effective_profile=snap.effective_profile)
    steps: list[dict[str, Any]] = []

    try:
        # Step: lazy startup state check before load
        steps.append({"step": "pre_load_state", "state": svc.state.value, "ok": svc.state.value in {"UNLOADED", "DISABLED"}})

        # Step: load model
        t0 = time.perf_counter()
        load_res = svc.load()
        proc_obs = load_res.get("process") or {}
        port = load_res.get("port") or proc_obs.get("port")
        steps.append({"step": "load_model", "ok": bool(port or load_res.get("already_ready")), "startup_ms": load_res.get("startup_duration_ms"), "port": port, "rss_mb": proc_obs.get("rss_mb")})

        # Step: fast deterministic command bypasses LLM
        d_fast = router.route("volume 25% kar do")
        steps.append({"step": "deterministic_bypass", "ok": d_fast.route_type.value == "DETERMINISTIC_RULE" and d_fast.tool_proposal is not None})

        # Step: EN, HI, Hinglish preview inference
        prompts = [
            ("en_preview", "en", "What can a lightweight Windows assistant do? Reply in two short sentences."),
            ("hi_preview", "hi", "एक हल्का विंडोज़ असिस्टेंट क्या कर सकता है? दो छोटे वाक्यों में बताइए।"),
            ("hinglish_preview", "hinglish", "JARVIS Lite kya hota hai? Short me batao."),
        ]
        for label, loc, text in prompts:
            inf = svc.generate(
                InferenceRequest(
                    request_id=f"smoke-{label}",
                    input_text=text,
                    generation_mode=GenerationMode.CHAT_PREVIEW,
                    locale_hint=loc,
                    maximum_output_tokens=96,
                )
            )
            steps.append(
                {
                    "step": label,
                    "ok": inf.status == "OK" and bool(inf.generated_text) and not inf.tool_execution_performed,
                    "duration_ms": inf.inference_duration_ms,
                    "completion_tokens": inf.completion_tokens,
                    "tok_per_sec": inf.tokens_per_second,
                    "sample_reply": inf.generated_text,
                }
            )

        # Step: verify memory & process ownership
        st_ready = svc.inspect_status(verify_assets=False)
        steps.append({"step": "post_inference_status", "ok": st_ready["flags"]["OPERATIONALLY_VERIFIED"], "state": st_ready["state"]})
    finally:
        ok_unload, err_unload = svc.unload()
        shutdown_ok = ok_unload
        managed_left = _find_managed_server_pids(root / cfg.ai.runtime.runtime_directory)
        steps.append({"step": "unload_and_orphan_check", "ok": shutdown_ok and len(managed_left) == 0, "error": err_unload, "leftover_pids": managed_left})

    all_ok = all(s.get("ok") for s in steps)
    return {
        "status": "PASSED" if all_ok else "FAILED",
        "operationally_verified": all_ok,
        "elapsed_total_ms": round((time.perf_counter() - t0) * 1000.0, 2) if "t0" in locals() else 0.0,
        "steps": steps,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run controlled local Qwen2.5-0.5B CPU smoke verification.")
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    args = parser.parse_args(argv)

    result = run_smoke_test(enable_in_memory=True)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"Smoke Status: {result['status']}")
        for s in result.get("steps", []):
            print(f" - {s['step']}: ok={s.get('ok')} details={ {k: v for k, v in s.items() if k not in {'step', 'ok'}} }")
    if result["status"] == "SKIPPED_ASSETS_MISSING":
        return 0
    return 0 if result["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
