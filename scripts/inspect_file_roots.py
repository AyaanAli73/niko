"""Read-only inspection CLI for Windows Known Folders and JARVIS approved file roots."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect discovered Known Folders and approved search roots.")
    parser.add_argument("--json", action="store_true", help="Output structured JSON.")
    parser.add_argument(
        "--include-paths",
        action="store_true",
        help="Include full resolved filesystem paths in output (hidden by default for privacy).",
    )
    args = parser.parse_args(argv)

    mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = mgr.load()
    fl_cfg = snap.config.files
    include_paths = bool(args.include_paths or snap.config.diagnostics.include_personal_paths)
    roots = ApprovedRootRegistry(fl_cfg, project_root=PROJECT_ROOT).list_roots()
    payload = {
        "files_enabled": fl_cfg.enabled,
        "require_explicit_root_approval": fl_cfg.require_explicit_root_approval,
        "approved_count": sum(1 for r in roots if r.is_searchable),
        "roots": [r.to_dict(include_personal_paths=include_paths) for r in roots],
    }

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"File Search Enabled: {payload['files_enabled']} | Approved Roots: {payload['approved_count']}")
        for r in payload["roots"]:
            print(
                f"  - {r['root_id']:<10} state={r['approval_state']:<18} "
                f"source={r['source']:<22} path={r['resolved_path']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
