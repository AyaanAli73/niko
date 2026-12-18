"""Controlled synthetic smoke test for Phase 04 Part 4.1 scoped file search."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT  # noqa: E402
from jarvis_lite.config.loader import build_config_from_dict, deep_merge  # noqa: E402
from jarvis_lite.tools.files import FileToolService  # noqa: E402
from tests.fixtures.files.fixture_builder import build_synthetic_file_workspace  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run isolated synthetic scoped file search smoke verification.")
    parser.add_argument("--json", action="store_true", help="Output JSON report.")
    args = parser.parse_args(argv)

    with tempfile.TemporaryDirectory(prefix="jarvis_files_smoke_") as tmp:
        ws = build_synthetic_file_workspace(Path(tmp))
        merged = deep_merge(
            DEFAULT_CONFIG_DICT,
            {
                "files": {
                    "enabled": True,
                    "roots": {
                        "desktop": {"approved": True, "path": "", "aliases": []},
                        "documents": {"approved": True, "path": "", "aliases": []},
                        "downloads": {"approved": True, "path": "", "aliases": []},
                    },
                }
            },
        )
        cfg = build_config_from_dict(merged).files
        svc = FileToolService(
            files_config=cfg,
            project_root=PROJECT_ROOT,
            known_folder_resolver=ws.known_folder_resolver,
            home_dir=ws.home_dir,
            session_id="smoke-session",
        )
        pdf_res = svc.find(root="Downloads", extension=".pdf")
        latest_res = svc.find_latest(root="Downloads", limit=2)
        meta_res = svc.get_metadata(index=1)
        list_res = svc.list_directory(root="Desktop")

        passed = (
            pdf_res.status == "VERIFIED"
            and pdf_res.returned_count >= 4
            and all(m.extension == ".pdf" for m in pdf_res.matches)
            and all("Downloads_Outside" not in m.full_path for m in pdf_res.matches)
            and latest_res.status in {"VERIFIED", "PARTIAL"}
            and latest_res.returned_count == 2
            and meta_res.name == latest_res.matches[0].name
            and list_res.status == "VERIFIED"
        )
        report = {
            "passed": passed,
            "pdf_count": pdf_res.returned_count,
            "latest_top": latest_res.matches[0].name if latest_res.matches else None,
            "meta_verified_name": meta_res.name,
            "desktop_root_items": list_res.returned_count,
            "skipped_protected_dirs": pdf_res.skipped_protected_dirs,
        }
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(f"Smoke Result: {'PASS' if passed else 'FAIL'} -> {report}")
        return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
