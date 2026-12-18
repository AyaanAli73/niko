"""Central troubleshooting and foundation health diagnostic CLI."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.core.health import run_health_check
from jarvis_lite.core.resource_budget import take_resource_snapshot


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.doctor",
        description="JARVIS Lite Doctor — central configuration, resource, and foundation diagnostics.",
    )
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON only.")
    parser.add_argument("--verbose", action="store_true", help="Include detailed component breakdown.")
    parser.add_argument("--config-only", action="store_true", help="Run configuration and foundation health checks.")
    parser.add_argument("--resources", action="store_true", help="Display live CPU, RAM, and disk snapshot.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON health report to data/diagnostics/.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    root = resolve_project_root()
    try:
        if args.resources:
            snap = take_resource_snapshot(root)
            if args.json:
                print(json.dumps(snap.to_dict(), indent=2))
            else:
                print("==============================================")
                print("     JARVIS LITE - RESOURCE SNAPSHOT")
                print("==============================================")
                print(f"System Total RAM (MiB) : {snap.system_total_ram_mb}")
                print(f"System Avail RAM (MiB) : {snap.system_available_ram_mb}")
                print(f"Process RSS (MiB)      : {snap.process_rss_mb}")
                print(f"CPU Utilization (%)    : {snap.cpu_percent}")
                print(f"Logical CPUs           : {snap.logical_cpus}")
                print(f"Free Disk (GiB)        : {snap.disk_free_gb}")
                print("==============================================")
            return 0

        mgr = ConfigurationManager(project_root=root)
        report = run_health_check(project_root=root, config_manager=mgr)

        if args.save_report:
            out_dir = root / "data" / "diagnostics"
            out_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_file = out_dir / f"doctor_report_{ts}.json"
            counter = 1
            while out_file.exists():
                out_file = out_dir / f"doctor_report_{ts}_{counter}.json"
                counter += 1
            out_file.write_text(report.to_json(), encoding="utf-8")

        if args.json:
            print(report.to_json())
            return 0 if report.foundation_ready else 1

        print("==============================================")
        print("         JARVIS LITE - DOCTOR")
        print(f"     {report.project} | {report.version}")
        print("==============================================")
        print(f"Overall Status     : {report.overall_status}")
        print(f"Foundation Ready   : {report.foundation_ready}")
        print(f"Config Status      : {report.configuration_status}")
        print(f"Requested Profile  : {report.requested_profile}")
        print(f"Effective Profile  : {report.effective_profile}")
        snap = report.resource_snapshot
        print(
            f"Resources          : Avail RAM {snap.get('system_available_ram_mb')} MiB | "
            f"Free Disk {snap.get('disk_free_gb')} GiB | CPUs {snap.get('logical_cpus')}"
        )

        print("\nFoundation Components:")
        for c in report.components:
            if c.implemented:
                print(f"  [{c.status:<9}] {c.display_name}: {c.message}")

        if args.verbose:
            print("\nFuture Components (Not Implemented Yet):")
            for c in report.components:
                if not c.implemented:
                    print(f"  [{c.status:<15}] {c.display_name}")

        if report.warnings:
            print("\nWarnings:")
            for w in report.warnings:
                print(f"  - {w}")

        if report.errors:
            print("\nErrors:")
            for e in report.errors:
                print(f"  - {e}")

        if report.recommendations:
            print("\nRecommendations:")
            for r in report.recommendations:
                print(f"  - {r}")

        print("==============================================")
        return 0 if report.foundation_ready else 1
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        if args.json:
            print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        else:
            print(f"Doctor failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
