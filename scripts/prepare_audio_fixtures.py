"""Developer CLI to validate Part 6.2 synthetic VAD fixtures and boundary definitions."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tests.fixtures.audio.fixture_builder import build_vad_scenario  # noqa: E402


def inspect_fixture_manifest() -> dict[str, Any]:
    manifest_path = PROJECT_ROOT / "tests" / "fixtures" / "audio" / "vad_cases.jsonl"
    synthetic_rows: list[dict[str, Any]] = []
    prompt_rows: list[dict[str, Any]] = []
    for raw_line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        row = json.loads(line)
        if row.get("kind") == "synthetic":
            scen = build_vad_scenario(row["scenario"])
            synthetic_rows.append(
                {
                    "case_id": row["case_id"],
                    "scenario": scen.name,
                    "byte_length": len(scen.pcm_bytes),
                    "expected_status": row["expected_status"],
                }
            )
        else:
            prompt_rows.append(row)

    return {
        "manifest_path": str(manifest_path),
        "synthetic_count": len(synthetic_rows),
        "evaluation_prompt_count": len(prompt_rows),
        "synthetic_scenarios": synthetic_rows,
        "evaluation_prompts": prompt_rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate synthetic VAD audio fixtures manifest.")
    parser.add_argument("--json", action="store_true", help="Print JSON summary.")
    args = parser.parse_args(argv)
    info = inspect_fixture_manifest()
    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=False))
    else:
        print(f"Manifest: {info['manifest_path']}")
        print(f"Synthetic scenarios: {info['synthetic_count']}, Eval prompts (pending user consent): {info['evaluation_prompt_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
