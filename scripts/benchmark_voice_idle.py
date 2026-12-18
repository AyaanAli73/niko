"""Benchmark idle, PTT-ready, wake-armed, wake-suspended, and disabled CPU/RAM usage."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.evaluation import run_idle_voice_benchmark
from jarvis_lite.voice.wakeword import OpenWakeWordProvider


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark JARVIS Lite idle & wake-word CPU/RAM impact.")
    parser.add_argument("--frames", type=int, default=60, help="Number of 80ms wake frames to measure.")
    parser.add_argument("--real-wake", action="store_true", help="Benchmark real OpenWakeWord ONNX if installed.")
    parser.add_argument("--save-report", action="store_true", help="Save docs/reports/voice_idle_benchmark_latest.json.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    provider = None
    if args.real_wake:
        cand = OpenWakeWordProvider(config=cfg.voice.wakeword, project_root=root)
        if cand.is_available() and cand.initialize():
            provider = cand

    report = run_idle_voice_benchmark(
        config=cfg,
        budget_manager=budget,
        wake_provider=provider,
        frames=args.frames,
    )
    if args.save_report:
        out_path = (root / "docs" / "reports" / "voice_idle_benchmark_latest.json").resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
