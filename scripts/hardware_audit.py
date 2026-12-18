"""CLI entry point for JARVIS Lite Hardware Audit (Phase 01, Part 1.1)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from diagnostics.audit import run_hardware_audit
from diagnostics.report import format_text_report, save_report_files

MIN_SAMPLE_SECONDS = 1.0
MAX_SAMPLE_SECONDS = 120.0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.hardware_audit",
        description="JARVIS Lite Hardware Audit, System Diagnostics & Profile Selector.",
    )
    parser.add_argument(
        "--sample-seconds",
        type=float,
        default=5.0,
        help="Performance baseline sampling duration in seconds (1.0 - 120.0, default: 5.0).",
    )
    parser.add_argument(
        "--scenario",
        type=str,
        default="idle",
        help="Label for the baseline scenario (e.g., 'idle' or 'browser-open').",
    )
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="Print only the JSON report to stdout.",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI colors in terminal output (plain text).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/diagnostics"),
        help="Directory to save diagnostic reports (default: data/diagnostics).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the hardware audit CLI and return documented exit code (0, 1, or 2)."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    if not (MIN_SAMPLE_SECONDS <= args.sample_seconds <= MAX_SAMPLE_SECONDS):
        print(
            f"Error: --sample-seconds must be between {MIN_SAMPLE_SECONDS} and {MAX_SAMPLE_SECONDS}.",
            file=sys.stderr,
        )
        return 2

    try:
        report = run_hardware_audit(
            sample_seconds=args.sample_seconds,
            scenario=args.scenario,
            project_path=Path.cwd(),
        )
        json_path, txt_path = save_report_files(report, args.output_dir)

        if args.json_only:
            print(report.to_json())
        else:
            print(format_text_report(report))
            print(f"Saved JSON report : {json_path}")
            print(f"Saved text report : {txt_path}")

        if report.compatibility.get("overall_status") == "FAILED":
            return 1
        return 0
    except KeyboardInterrupt:
        print("\nAudit interrupted by user (Ctrl+C). No partial report saved.", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Error writing diagnostic report: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"Unexpected audit error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
