"""Controlled synthetic Windows smoke test for Phase 04 Part 4.2 create and rename mutations."""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.tools.file_control.mutations.errors import FileMutationError  # noqa: E402
from jarvis_lite.tools.file_control.mutations.models import MutationOutcome  # noqa: E402
from jarvis_lite.tools.files import FileToolService  # noqa: E402
from tests.fixtures.files.mutation_fixture_builder import (  # noqa: E402
    build_mutation_fixture,
    build_test_files_config,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run isolated synthetic Part 4.2 mutation smoke checks.")
    parser.add_argument("--json", action="store_true", help="Output JSON report.")
    args = parser.parse_args(argv)

    checks: dict[str, bool] = {}
    with tempfile.TemporaryDirectory(prefix="jarvis_mut_smoke_") as tmp:
        tmp_root = Path(tmp)
        ws = build_mutation_fixture(tmp_root)
        cfg = build_test_files_config(
            desktop_write=True,
            documents_write=True,
            downloads_write=False,
            downloads_approved=True,
            allow_source=False,
        )
        svc = FileToolService(
            files_config=cfg,
            project_root=PROJECT_ROOT,
            known_folder_resolver=ws.known_folder_resolver,
            home_dir=ws.home_dir,
            session_id="mut-smoke-session",
        )

        # 1. Folder creation checkpoint + duplicate collision refusal
        mk_dir = svc.create_folder(str(ws.desktop_dir / "Python Projects"))
        checks["create_folder_verified"] = (
            mk_dir.outcome == MutationOutcome.FOLDER_CREATED_VERIFIED
            and (ws.desktop_dir / "Python Projects").is_dir()
        )
        dup_dir = svc.create_folder(str(ws.desktop_dir / "Python Projects"))
        checks["duplicate_folder_refused"] = (
            dup_dir.outcome == MutationOutcome.DESTINATION_COLLISION
            and dup_dir.error_code == "DESTINATION_ALREADY_EXISTS"
        )

        # 2. Exclusive empty file creation + duplicate collision preserves original bytes
        mk_file = svc.create_file(root="documents", name="notes.txt")
        checks["create_file_verified"] = (
            mk_file.outcome == MutationOutcome.FILE_CREATED_VERIFIED
            and (ws.documents_dir / "notes.txt").stat().st_size == 0
        )
        orig_bytes = (ws.desktop_dir / "existing.txt").read_bytes()
        dup_file = svc.create_file(root="desktop", name="existing.txt")
        checks["duplicate_file_no_overwrite"] = (
            dup_file.outcome == MutationOutcome.DESTINATION_COLLISION
            and (ws.desktop_dir / "existing.txt").read_bytes() == orig_bytes
        )

        # 3. Unicode folder + file creation
        uni_dir = svc.create_folder(root="desktop", name="नया प्रोजेक्ट")
        uni_file = svc.create_file(root="desktop", name="मेरी फाइल.txt")
        checks["unicode_creation"] = (
            uni_dir.outcome == MutationOutcome.FOLDER_CREATED_VERIFIED
            and (ws.desktop_dir / "नया प्रोजेक्ट").is_dir()
            and uni_file.outcome == MutationOutcome.FILE_CREATED_VERIFIED
            and (ws.desktop_dir / "मेरी फाइल.txt").is_file()
        )

        # 4. File rename with confirmation + destination collision preserves both files
        conf_req = svc.rename_file(root="desktop", source_relative_path="rename_me.txt", new_name="renamed_ok.txt")
        token = conf_req.confirmation_reference
        ren_ok = svc.rename_file(
            root="desktop",
            source_relative_path="rename_me.txt",
            new_name="renamed_ok.txt",
            confirmation_reference=token,
        )
        checks["file_rename_confirmed_verified"] = (
            conf_req.outcome == MutationOutcome.CONFIRMATION_REQUIRED
            and ren_ok.outcome == MutationOutcome.FILE_RENAMED_VERIFIED
            and not (ws.desktop_dir / "rename_me.txt").exists()
            and (ws.desktop_dir / "renamed_ok.txt").read_bytes() == b"RENAME_PAYLOAD_BYTES_123"
        )

        doc_col = svc.rename_file(root="documents", source_relative_path="report.txt", new_name="project.txt")
        checks["rename_collision_preserves_both"] = (
            doc_col.outcome == MutationOutcome.DESTINATION_COLLISION
            and (ws.documents_dir / "report.txt").read_bytes() == b"ORIGINAL_REPORT_BYTES"
            and (ws.documents_dir / "project.txt").read_bytes() == b"EXISTING_PROJECT_BYTES_KEEP_INTACT"
        )

        # 5. Folder rename preserving nested child file
        fld_conf = svc.rename_folder(root="desktop", source_relative_path="Old Project", new_name="New Project")
        fld_ok = svc.rename_folder(
            root="desktop",
            source_relative_path="Old Project",
            new_name="New Project",
            confirmation_reference=fld_conf.confirmation_reference,
        )
        checks["folder_rename_preserves_contents"] = (
            fld_ok.outcome == MutationOutcome.FOLDER_RENAMED_VERIFIED
            and (ws.desktop_dir / "New Project" / "readme.md").read_bytes() == b"# Old Project\n"
        )

        # 6. Outside-root and read-only root rejections
        outside_err = ""
        try:
            svc.create_folder(str(ws.outside_dir / "Escape"))
        except FileMutationError as exc:
            outside_err = exc.error_code
        ro_err = ""
        try:
            svc.create_folder(str(ws.downloads_dir / "ShouldFail"))
        except FileMutationError as exc:
            ro_err = exc.error_code
        checks["outside_root_refused"] = outside_err == "PATH_OUTSIDE_APPROVED_ROOT" and not (ws.outside_dir / "Escape").exists()
        checks["read_only_root_denied"] = ro_err == "FILE_WRITE_PERMISSION_DENIED" and not (ws.downloads_dir / "ShouldFail").exists()

        # 7. Pre-mutation cancellation
        ev = threading.Event()
        ev.set()
        cancel_err = ""
        try:
            svc.create_folder(root="desktop", name="NeverCreated", cancel_token=ev)
        except FileMutationError as exc:
            cancel_err = exc.error_code
        checks["cancellation_blocks_write"] = cancel_err == "CANCELLED" and not (ws.desktop_dir / "NeverCreated").exists()

        # 8. NTFS junction protection check (on Windows)
        if platform.system() == "Windows":
            junc = ws.desktop_dir / "EscapeJunc"
            proc = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(junc), str(ws.outside_dir)],
                capture_output=True,
                check=False,
            )
            if proc.returncode == 0 and os.path.lexists(junc):
                j_err = ""
                try:
                    svc.create_folder(root="desktop", relative_parent="EscapeJunc", name="InsideOutside")
                except FileMutationError as exc:
                    j_err = exc.error_code
                checks["junction_escape_blocked"] = j_err == "REPARSE_POINT_REJECTED" and not (ws.outside_dir / "InsideOutside").exists()

        # 9. Search snapshot invalidation after rename
        svc.find(root="desktop", extension=".txt")
        snap_before = svc.search_status()["snapshot"]["active_snapshots"]
        c2 = svc.rename_file(index=1, new_name="snapshot_renamed.txt")
        r2 = svc.rename_file(index=1, new_name="snapshot_renamed.txt", confirmation_reference=c2.confirmation_reference)
        snap_after = svc.search_status()["snapshot"]["active_snapshots"]
        checks["snapshot_rename_and_invalidation"] = (
            r2.outcome == MutationOutcome.FILE_RENAMED_VERIFIED
            and snap_before == 1
            and snap_after == 0
        )

    all_passed = bool(checks) and all(checks.values())
    report = {
        "python_version": platform.python_version(),
        "passed": all_passed,
        "checks": checks,
    }
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"File Mutation Smoke Result: {'PASS' if all_passed else 'FAIL'}")
        for k, v in checks.items():
            print(f"  - {k:<35}: {'PASS' if v else 'FAIL'}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
