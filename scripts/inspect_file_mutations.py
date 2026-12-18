"""Read-only inspection CLI for Phase 04 Part 4.2 filesystem mutation policies and permissions."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.tools.files import FileToolService  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect filesystem mutation capabilities, policies, and permissions.")
    parser.add_argument("--capabilities", action="store_true", help="Show supported and prohibited operations.")
    parser.add_argument("--policies", action="store_true", help="Show effective [files.mutations] safety policies.")
    parser.add_argument("--permissions", action="store_true", help="Show per-root read/write permission breakdown.")
    parser.add_argument("--json", action="store_true", help="Output structured JSON.")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    mgr.load()
    caps = FileToolService(config_manager=mgr, project_root=PROJECT_ROOT).mutation_capabilities()

    show_all = not (args.capabilities or args.policies or args.permissions)
    payload: dict[str, object] = {
        "files_enabled": caps["files_enabled"],
        "mutations_enabled": caps["mutations_enabled"],
    }
    if show_all or args.capabilities:
        payload["supported_operations"] = caps["supported_operations"]
        payload["prohibited_operations"] = caps["prohibited_operations"]
        payload["backend_guarantees"] = {
            "folder_creation": "os.mkdir (exclusive ERROR_ALREADY_EXISTS)",
            "file_creation": "open(dest, 'xb') (exclusive empty creation, no truncation)",
            "rename": "Windows kernel32.MoveFileExW(..., dwFlags=0) (no replacement, same volume)",
            "reparse_protection": "non-following os.lstat across root, ancestors, source, and destination",
        }
    if show_all or args.policies:
        payload["policies"] = caps["policies"]
    if show_all or args.permissions:
        payload["roots"] = caps["roots"]

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"Files Enabled: {caps['files_enabled']} | Mutations Enabled: {caps['mutations_enabled']}"
        )
        if "supported_operations" in payload:
            print(f"  Supported: {', '.join(caps['supported_operations'])}")
            print(f"  Blocked  : {', '.join(caps['prohibited_operations'])}")
        if "policies" in payload:
            p = caps["policies"]
            print(
                f"  Policies : overwrite={p['allow_overwrite']}, rename_confirm={p['require_rename_confirmation']}, "
                f"retries={p['max_mutation_retries']}, text_exts={p['allowed_text_extensions']}"
            )
        if "roots" in payload:
            for r in caps["roots"]:
                print(
                    f"  - {r['root_id']:<10} state={r['approval_state']:<18} "
                    f"mkdir={r['allow_create_folder']} mkfile={r['allow_create_file']} "
                    f"renfile={r['allow_rename_file']} rendir={r['allow_rename_folder']}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
