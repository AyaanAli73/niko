"""Evaluation, benchmark, and quality-gate report writers (JSON, Markdown, stdlib CSV)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from jarvis_lite.brain.evaluation.models import CaseEvaluationOutcome


def write_evaluation_artifacts(
    *,
    project_root: Path,
    category: str,
    report_name: str,
    payload: dict[str, Any],
    outcomes: list[CaseEvaluationOutcome] | None = None,
    max_csv_rows: int = 500,
) -> dict[str, str]:
    """Persist sanitized JSON report, concise Markdown summary, and optional CSV rows."""
    subdir = {
        "evaluation": "evaluations",
        "benchmark": "benchmarks",
        "quality_gate": "quality_reports",
    }.get(category, "evaluations")
    out_dir = project_root / "data" / subdir
    out_dir.mkdir(parents=True, exist_ok=True)

    json_path = out_dir / f"{report_name}.json"
    md_path = out_dir / f"{report_name}.md"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        f"# JARVIS Lite — {report_name}",
        "",
        f"- Schema Version: `{payload.get('schema_version', 1)}`",
        f"- Timestamp: `{payload.get('timestamp', '')}`",
        f"- Overall Status: `{payload.get('overall_status', payload.get('evaluation_mode', ''))}`",
    ]
    if "phase_05_complete" in payload:
        md_lines.append(f"- Phase 05 Complete: `{payload['phase_05_complete']}`")
    if "phase_06_ready" in payload:
        md_lines.append(f"- Phase 06 Ready: `{payload['phase_06_ready']}`")
    if "summary" in payload:
        md_lines.append(f"- Summary: {payload['summary']}")
    md_lines.append("")
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    written: dict[str, str] = {
        "json": str(json_path.relative_to(project_root)).replace("\\", "/"),
        "markdown": str(md_path.relative_to(project_root)).replace("\\", "/"),
    }

    if outcomes:
        csv_path = out_dir / f"{report_name}_cases.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    "case_id",
                    "split",
                    "locale",
                    "domain",
                    "mode",
                    "expected_outcome",
                    "actual_status",
                    "proposed_kind",
                    "selected_tool_id",
                    "exact_plan_match",
                    "used_model",
                    "unsafe_proposal",
                    "unsafe_dispatch",
                    "failure_category",
                    "latency_ms",
                ]
            )
            for row in outcomes[:max_csv_rows]:
                writer.writerow(
                    [
                        row.case_id,
                        row.split,
                        row.locale,
                        row.domain,
                        row.mode,
                        row.expected_outcome,
                        row.actual_status,
                        row.proposed_kind,
                        row.selected_tool_id or "",
                        row.exact_plan_match,
                        row.used_model,
                        row.unsafe_proposal,
                        row.unsafe_dispatch,
                        row.failure_category or "",
                        row.latency_ms,
                    ]
                )
        written["csv"] = str(csv_path.relative_to(project_root)).replace("\\", "/")

    return written


def load_latest_quality_report(project_root: Path) -> dict[str, Any] | None:
    """Inspect latest saved Phase 05 quality-gate JSON without executing benchmarks."""
    qdir = project_root / "data" / "quality_reports"
    if not qdir.is_dir():
        return None
    target = qdir / "phase_05_intelligence_quality_gate.json"
    if target.is_file():
        try:
            return json.loads(target.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None
    files = sorted(qdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return None
    try:
        return json.loads(files[0].read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
