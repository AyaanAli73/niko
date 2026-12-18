"""Developer inspection utility for Phase 04 Part 4.4 document & PDF tools."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.tools.catalog import register_builtin_tools  # noqa: E402
from jarvis_lite.tools.document_control.pdf.dependency import inspect_pdf_dependency  # noqa: E402
from jarvis_lite.tools.document_control.pdf.resource_limits import (  # noqa: E402
    probe_job_object_support,
    resolve_effective_pdf_limits,
)
from jarvis_lite.tools.document_control.viewer_registry import DocumentViewerRegistry  # noqa: E402
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402

PART44_TOOL_IDS = (
    "documents.open",
    "documents.get_metadata",
    "documents.status",
    "documents.inspect_viewers",
    "documents.clear_context",
    "documents.pdf_metadata",
    "documents.pdf_page_count",
    "documents.pdf_extract_text",
    "documents.pdf_search",
)


def collect_document_tools_report() -> dict[str, Any]:
    mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = mgr.load()
    docs = snap.config.documents
    fl = snap.config.files
    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    dep = inspect_pdf_dependency()
    job = probe_job_object_support()
    viewers = DocumentViewerRegistry().list_available_viewers()
    limits = resolve_effective_pdf_limits(docs.pdf, perf_cfg=snap.config.performance)

    return {
        "schema_version": snap.config.schema_version,
        "documents_enabled": docs.enabled,
        "pdf_extraction_enabled": docs.pdf.extraction_enabled,
        "registered_part44_tools": [tid for tid in PART44_TOOL_IDS if reg.contains(tid)],
        "missing_part44_tools": [tid for tid in PART44_TOOL_IDS if not reg.contains(tid)],
        "supported_document_types": {
            "core": [".pdf", ".txt", ".md"],
            "optional_source_code": [".py", ".js", ".html", ".css", ".json"],
            "allow_source_editor_opening": docs.allow_source_editor_opening,
        },
        "viewers": viewers,
        "pdf_dependency": dep,
        "worker_controls": job,
        "effective_limits": limits.to_dict(),
        "security_policies": {
            "require_verified_handler": docs.require_verified_handler,
            "require_approved_root": docs.require_approved_root,
            "allow_remote_documents": docs.allow_remote_documents,
            "allow_executable_opening": docs.allow_executable_opening,
            "allow_document_upload": docs.allow_document_upload,
            "require_worker_resource_controls": docs.pdf.require_worker_resource_controls,
            "allow_encrypted_extraction": docs.pdf.allow_encrypted_extraction,
            "allow_ocr": docs.pdf.allow_ocr,
            "persist_extracted_text": docs.pdf.persist_extracted_text,
            "log_document_contents": docs.pdf.log_document_contents,
        },
        "root_permissions": {
            rid: {
                "approved": r.approved,
                "allow_document_open": r.allow_document_open,
                "allow_pdf_extract": r.allow_pdf_extract,
                "allow_content_read": r.allow_content_read,
            }
            for rid, r in fl.roots.items()
        },
        "limitations": [
            "ShellExecuteExW activation does not guarantee external viewer tab-identity readback.",
            "Scanned/image-only PDF pages require OCR (scheduled for Phase 08) and return NO_EXTRACTABLE_TEXT / IMAGE_ONLY_SUSPECTED.",
            "pypdf is an optional pure-Python dependency (not installed by default if declined).",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect JARVIS Lite Part 4.4 document tools & viewers.")
    parser.add_argument("--capabilities", action="store_true")
    parser.add_argument("--viewers", action="store_true")
    parser.add_argument("--pdf-dependency", action="store_true")
    parser.add_argument("--limits", action="store_true")
    parser.add_argument("--security", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rep = collect_document_tools_report()

    if args.viewers:
        out: Any = rep["viewers"]
    elif args.pdf_dependency:
        out = rep["pdf_dependency"]
    elif args.limits:
        out = rep["effective_limits"]
    elif args.security:
        out = rep["security_policies"]
    elif args.capabilities:
        out = {
            "documents_enabled": rep["documents_enabled"],
            "pdf_extraction_enabled": rep["pdf_extraction_enabled"],
            "registered_part44_tools": rep["registered_part44_tools"],
            "supported_document_types": rep["supported_document_types"],
        }
    else:
        out = rep

    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print(json.dumps(out, indent=2))
    return 0 if not rep["missing_part44_tools"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
