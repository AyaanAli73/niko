"""Controlled Phase 04 Part 4.4 document discovery -> selection -> opening smoke & checkpoint test."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.tools.application_registry.models import ProcessRecord  # noqa: E402
from jarvis_lite.tools.document_control.document_launcher import (  # noqa: E402
    RawLaunchResult,
    SafeDocumentLauncher,
)
from jarvis_lite.tools.document_control.errors import DocumentControlError  # noqa: E402
from jarvis_lite.tools.document_control.models import (  # noqa: E402
    DocumentLaunchOutcome,
    DocumentOpenOutcome,
)
from jarvis_lite.tools.document_control.viewer_registry import DocumentViewerRegistry  # noqa: E402
from tests.fixtures.documents.fixture_builder import build_document_sandbox  # noqa: E402


def run_document_smoke(*, run_live: bool = False) -> dict[str, Any]:
    live_opt_in = run_live or (os.environ.get("JARVIS_RUN_DOCUMENT_SMOKE", "").strip() == "1")
    with tempfile.TemporaryDirectory(prefix="jarvis_doc_smoke_") as tmp:
        tmp_path = Path(tmp)
        launched_records: list[dict[str, str]] = []

        if live_opt_in:
            sb = build_document_sandbox(tmp_path)
        else:
            def _fake_popen(exe: Path, doc: Path) -> RawLaunchResult:
                launched_records.append({"mode": "explicit", "exe": exe.name, "doc": doc.name})
                return RawLaunchResult(True, 99999, True, message="Mocked explicit viewer launch")

            def _fake_shellexec(doc: Path, parent: Path) -> RawLaunchResult:
                launched_records.append({"mode": "shellexec", "doc": doc.name, "parent": parent.name})
                return RawLaunchResult(True, None, False, message="Mocked ShellExecuteExW acceptance")

            sb = build_document_sandbox(
                tmp_path,
                launcher=SafeDocumentLauncher(shellexec_fn=_fake_shellexec, popen_fn=_fake_popen),
                verify_launch_fn=lambda *, target, viewer, raw, **kw: DocumentLaunchOutcome(
                    status="OK",
                    outcome=DocumentOpenOutcome.DOCUMENT_ACTIVATION_REQUESTED,
                    document_id=target.document_id,
                    root_id=target.root_id,
                    relative_path=target.relative_path,
                    viewer_app_id=viewer.app_id,
                    viewer_display_name=viewer.display_name,
                    activation_accepted=raw.accepted,
                    process_observed=bool(raw.spawned_pid),
                    window_observed=False,
                    document_identity_verified=False,
                    spawned_pid=raw.spawned_pid,
                    side_effect_possible=True,
                    message="Sandbox activation recorded cleanly.",
                ),
            )

        # Original Phase 04 checkpoint: files.find(root="downloads", extension=".pdf") -> documents.open(index=1)
        search_sum = sb.service._files.find(root="downloads", extension=".pdf", sort_by="name_asc")
        first_match = search_sum.matches[0] if search_sum.matches else None

        open_res = sb.service.open_document(index=1, viewer="microsoft_edge" if live_opt_in else None)
        meta_res = sb.service.get_metadata(root="downloads", relative_path="notes.txt")
        viewers = DocumentViewerRegistry().list_available_viewers()

        # Verify outside-root traversal refusal
        outside_blocked = False
        try:
            sb.service.open_document(root="downloads", relative_path="..\\outside.pdf")
        except DocumentControlError as exc:
            outside_blocked = exc.error_code in {"PATH_OUTSIDE_APPROVED_ROOT", "PROTECTED_PATH"}

        ok = (
            len(search_sum.matches) >= 1
            and first_match is not None
            and open_res.activation_accepted
            and meta_res.filename == "notes.txt"
            and outside_blocked
        )
        return {
            "status": "OK" if ok else "FAILED",
            "live_viewer_mode": live_opt_in,
            "pdf_matches_found": len(search_sum.matches),
            "selected_first_pdf": first_match.name if first_match else None,
            "open_outcome": open_res.outcome.value,
            "viewer_used": open_res.viewer_display_name,
            "outside_root_blocked": outside_blocked,
            "installed_pdf_viewers": [v["app_id"] for v in viewers["pdf_viewers"]],
            "installed_text_editors": [v["app_id"] for v in viewers["text_editors"]],
            "mocked_launches": launched_records,
        }


def main(argv: list[str] | None = None) -> int:
    _ = ProcessRecord
    parser = argparse.ArgumentParser(description="Run Part 4.4 document opening checkpoint smoke test.")
    parser.add_argument("--run-live", action="store_true", help="Launch real Windows viewer for fixture PDF.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rep = run_document_smoke(run_live=args.run_live)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(rep)
    return 0 if rep["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
