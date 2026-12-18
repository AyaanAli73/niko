"""Configuration validation, initialization, and inspection CLI."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from jarvis_lite.config.errors import ConfigurationError
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.check_config",
        description="Validate, initialize, and inspect JARVIS Lite configuration.",
    )
    parser.add_argument("--validate", action="store_true", help="Validate configuration files.")
    parser.add_argument("--show-effective", action="store_true", help="Display effective merged configuration.")
    parser.add_argument("--show-sources", action="store_true", help="Display configuration sources and overrides.")
    parser.add_argument(
        "--profile",
        type=str,
        default=None,
        help="Override requested profile (auto, ultra_lite, balanced, enhanced).",
    )
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON only.")
    parser.add_argument(
        "--init",
        action="store_true",
        help="Initialize config/config.toml from config/config.example.toml if missing.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)

    try:
        if args.init:
            target, created, _ = mgr.init_config(force=False)
            if not args.json:
                if created:
                    print(f"[PASS] Initialized configuration at: {target}")
                else:
                    print(f"[INFO] Configuration already exists (not overwritten): {target}")

        overrides: dict[str, Any] = {}
        if args.profile:
            overrides["performance"] = {"profile": args.profile}

        snapshot = mgr.load(runtime_overrides=overrides or None)

        if args.json:
            payload: dict[str, Any] = {
                "status": "valid",
                "requested_profile": snapshot.requested_profile,
                "recommended_hardware_profile": snapshot.recommended_hardware_profile,
                "effective_profile": snapshot.effective_profile,
                "sources": snapshot.sources,
                "warnings": snapshot.warnings,
                "constraints_applied": snapshot.constraints_applied,
            }
            if args.show_effective:
                payload["effective_config"] = snapshot.config.to_dict()
            print(json.dumps(payload, indent=2, ensure_ascii=False))
            return 0

        print("==============================================")
        print("     JARVIS LITE - CONFIGURATION CHECK")
        print("==============================================")
        print(f"Status              : VALID (schema v{snapshot.config.schema_version})")
        print(f"Requested Profile   : {snapshot.requested_profile}")
        print(f"Recommended HW      : {snapshot.recommended_hardware_profile}")
        print(f"Effective Profile   : {snapshot.effective_profile}")

        if args.show_sources or not (args.show_effective or args.validate):
            print(f"Sources             : {', '.join(snapshot.sources)}")

        if snapshot.warnings:
            print("\nWarnings:")
            for w in snapshot.warnings:
                print(f"  - {w}")

        if snapshot.constraints_applied:
            print("\nConstraints Applied:")
            for c in snapshot.constraints_applied:
                print(f"  - {c}")

        if args.show_effective:
            print("\nEffective Configuration:")
            print(json.dumps(snapshot.config.to_dict(), indent=2, ensure_ascii=False))

        print("==============================================")
        return 0
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 2
    except ConfigurationError as exc:
        if args.json:
            print(json.dumps({"status": "invalid", "error": str(exc)}, indent=2))
        else:
            print(f"[FAILED] Configuration error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        if args.json:
            print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        else:
            print(f"Unexpected error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
