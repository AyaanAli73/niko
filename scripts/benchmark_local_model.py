"""Benchmark local Qwen2.5-0.5B-Instruct CPU startup, latency, throughput, and RSS memory usage."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.brain.local_model.inference_service import LocalModelService  # noqa: E402
from jarvis_lite.brain.local_model.models import GenerationMode, InferenceRequest  # noqa: E402
from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.config.paths import resolve_project_root  # noqa: E402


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


def run_benchmark(
    *,
    profile: str | None = None,
    threads: int | None = None,
    context_tokens: int | None = None,
    iterations: int = 3,
    quick: bool = False,
) -> dict[str, Any]:
    root = resolve_project_root()
    cm = ConfigurationManager(project_root=root)
    rt_overrides: dict[str, Any] = {}
    if threads is not None:
        rt_overrides["threads"] = max(1, min(int(threads), 16))
    if context_tokens is not None:
        rt_overrides["context_tokens"] = max(512, min(int(context_tokens), 4096))

    overrides: dict[str, Any] = {"ai": {"enabled": True, **({"runtime": rt_overrides} if rt_overrides else {})}}
    if profile:
        overrides["performance"] = {"profile": profile}

    snap = cm.load(runtime_overrides=overrides)
    cfg = snap.config
    svc = LocalModelService(config=cfg, project_root=root, effective_profile=profile or snap.effective_profile)
    status = svc.inspect_status(verify_assets=False)

    if not status["flags"]["AVAILABLE"]:
        return {
            "status": "SKIPPED_ASSETS_MISSING",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "profile": profile or snap.effective_profile,
            "reason": "Verified model/runtime assets missing.",
        }

    iters = 1 if quick else max(1, min(iterations, 10))
    prompts = [
        "Explain CPU-first desktop AI in one concise sentence.",
        "Windows mein RAM kya karta hai? Short me batao.",
        "Tell me one advantage of offline software.",
    ]

    latencies: list[float] = []
    tps_values: list[float] = []
    rss_values: list[float] = []
    startup_ms: float | None = None

    try:
        load_res = svc.load()
        startup_ms = load_res.get("startup_duration_ms")
        for idx in range(iters):
            p = prompts[idx % len(prompts)]
            req = InferenceRequest(
                request_id=f"bench-{idx}-{int(time.monotonic()*1000)}",
                input_text=p,
                generation_mode=GenerationMode.CHAT_PREVIEW,
                maximum_output_tokens=64,
            )
            res = svc.generate(req)
            if res.status == "OK":
                latencies.append(res.inference_duration_ms)
                if res.tokens_per_second:
                    tps_values.append(res.tokens_per_second)
                rss_mb = res.resource_observations.get("rss_mb")
                if rss_mb:
                    rss_values.append(float(rss_mb))
    finally:
        svc.unload()

    leftover = _find_managed_server_pids(root / cfg.ai.runtime.runtime_directory)
    return {
        "status": "COMPLETED" if latencies else "FAILED",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model_id": cfg.ai.model_id,
        "profile": profile or snap.effective_profile,
        "iterations_completed": len(latencies),
        "cold_start_ms": startup_ms,
        "avg_latency_ms": round(mean(latencies), 2) if latencies else None,
        "min_latency_ms": round(min(latencies), 2) if latencies else None,
        "max_latency_ms": round(max(latencies), 2) if latencies else None,
        "avg_tokens_per_sec": round(mean(tps_values), 2) if tps_values else None,
        "peak_server_rss_mb": round(max(rss_values), 2) if rss_values else None,
        "leftover_processes": len(leftover),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark local Qwen2.5-0.5B-Instruct CPU performance.")
    parser.add_argument("--quick", action="store_true", help="Single iteration quick measurement.")
    parser.add_argument("--profile", type=str, default=None, help="Override performance profile.")
    parser.add_argument("--threads", type=int, default=None, help="Override CPU thread count.")
    parser.add_argument("--context", type=int, default=None, help="Override context tokens.")
    parser.add_argument("--iterations", type=int, default=3, help="Number of benchmark iterations.")
    parser.add_argument("--json", action="store_true", help="Output JSON report.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON benchmark report to data/diagnostics.")
    args = parser.parse_args(argv)

    rep = run_benchmark(
        profile=args.profile,
        threads=args.threads,
        context_tokens=args.context,
        iterations=args.iterations,
        quick=args.quick,
    )
    if args.save_report:
        out_dir = resolve_project_root() / "data" / "diagnostics"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "local_model_benchmark.json"
        out_file.write_text(json.dumps(rep, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(json.dumps(rep, indent=2))
    return 0 if rep["status"] in {"COMPLETED", "SKIPPED_ASSETS_MISSING"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
