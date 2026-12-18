"""Safe temporary-sandbox smoke test for Phase 04 Part 4.3 plain-text editing & atomic backups."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.defaults import get_default_config_dict  # noqa: E402
from jarvis_lite.config.loader import build_config_from_dict  # noqa: E402
from jarvis_lite.tools.file_control.known_folders import KNOWN_FOLDER_GUIDS  # noqa: E402
from jarvis_lite.tools.text import TextToolService  # noqa: E402


def run_text_edit_smoke() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="jarvis_text_smoke_") as tmp:
        tmp_path = Path(tmp)
        docs_dir = tmp_path / "approved_docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        proj_dir = tmp_path / "project_sandbox"
        proj_dir.mkdir(parents=True, exist_ok=True)

        raw = get_default_config_dict()
        raw["files"]["enabled"] = True
        raw["files"]["mutations"]["enabled"] = True
        raw["files"]["text"]["enabled"] = True
        raw["files"]["roots"]["documents"].update(
            {
                "approved": True,
                "path": str(docs_dir),
                "allow_create_folder": True,
                "allow_create_file": True,
                "allow_content_read": True,
                "allow_content_initialize": True,
                "allow_content_append": True,
                "allow_content_edit": True,
                "allow_content_replace": True,
            }
        )
        cfg = build_config_from_dict(raw)

        docs_guid = KNOWN_FOLDER_GUIDS["documents"][1]

        def _fake_known(guid_str: str) -> str | None:
            if guid_str.upper() == docs_guid.upper():
                return str(docs_dir)
            return None

        svc = TextToolService(
            files_config=cfg.files,
            text_gui_config=cfg.text_gui,
            project_root=proj_dir,
            known_folder_resolver=_fake_known,
            home_dir=tmp_path,
            session_id="smoke_text",
        )

        # 1. Create file with content
        c_res = svc.create_text(
            root="documents",
            name="notes.txt",
            text="Hello World\r\nनमस्ते\r\n",
        )
        # 2. Read back
        r_res = svc.read_text(root="documents", relative_path="notes.txt")
        # 3. Append
        a_res = svc.append_text(
            root="documents",
            relative_path="notes.txt",
            text="Meeting at 5 PM",
            append_newline=True,
            expected_version_id=r_res.version.version_id,
        )
        # 4. Replace snippet
        rep_res = svc.replace_text(
            root="documents",
            relative_path="notes.txt",
            old_text="Hello World",
            new_text="Namaste World",
            occurrence="first",
        )
        # 5. Last edit & final read
        last = svc.last_edit()
        final_read = svc.read_text(root="documents", relative_path="notes.txt")

        ok = (
            c_res.verified
            and a_res.verified
            and a_res.backup_verified
            and rep_res.verified
            and rep_res.backup_verified
            and "Namaste World" in final_read.content
            and "Meeting at 5 PM" in final_read.content
            and last["has_last_edit"]
        )
        return {
            "status": "OK" if ok else "FAILED",
            "created_verified": c_res.verified,
            "append_verified": a_res.verified,
            "append_backup_verified": a_res.backup_verified,
            "replace_verified": rep_res.verified,
            "replace_backup_verified": rep_res.backup_verified,
            "final_encoding": final_read.encoding,
            "final_newline_style": final_read.newline_style.value,
            "backup_count": last["backups"]["count"],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run temporary sandbox plain-text atomic editing smoke test.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)
    rep = run_text_edit_smoke()
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"Part 4.3 Text Edit Smoke: {rep['status']} -> {rep}")
    return 0 if rep["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
