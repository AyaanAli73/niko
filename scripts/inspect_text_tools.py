"""Inspect Phase 04 Part 4.3 text-editing, backup, encoding, and GUI typing readiness."""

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
from jarvis_lite.tools.registry import ToolRegistry  # noqa: E402
from jarvis_lite.tools.text import TextToolService  # noqa: E402

PART43_TOOL_IDS = (
    "files.read_text",
    "files.create_text",
    "files.initialize_text",
    "files.append_text",
    "files.replace_text",
    "files.replace_content",
    "files.preview_edit",
    "files.last_edit",
    "text.type",
    "text.inspect_target",
)


def collect_text_tools_report() -> dict[str, Any]:
    mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = mgr.load()
    fl = snap.config.files
    tg = snap.config.text_gui
    svc = TextToolService(config_manager=mgr, project_root=PROJECT_ROOT)
    reg = register_builtin_tools(ToolRegistry(), finalize=True)

    roots_summary = {
        rid: {
            "approved": rcfg.approved,
            "allow_create_file": rcfg.allow_create_file,
            "allow_content_read": rcfg.allow_content_read,
            "allow_content_initialize": rcfg.allow_content_initialize,
            "allow_content_append": rcfg.allow_content_append,
            "allow_content_edit": rcfg.allow_content_edit,
            "allow_content_replace": rcfg.allow_content_replace,
        }
        for rid, rcfg in fl.roots.items()
    }

    return {
        "schema_version": snap.config.schema_version,
        "text_editing_enabled": fl.text.enabled,
        "gui_typing_enabled": tg.enabled,
        "registered_part43_tools": [tid for tid in PART43_TOOL_IDS if reg.contains(tid)],
        "missing_part43_tools": [tid for tid in PART43_TOOL_IDS if not reg.contains(tid)],
        "text_policies": {
            "default_encoding": fl.text.default_encoding,
            "default_newline": fl.text.default_newline,
            "allow_source_file_editing": fl.text.allow_source_file_editing,
            "max_read_bytes": fl.text.max_read_bytes,
            "max_edit_bytes": fl.text.max_edit_bytes,
            "max_result_bytes": fl.text.max_result_bytes,
            "max_payload_bytes": fl.text.max_payload_bytes,
            "require_content_version_check": fl.text.require_content_version_check,
            "require_replacement_confirmation": fl.text.require_replacement_confirmation,
            "require_verified_backup": fl.text.require_verified_backup,
            "allow_automatic_merge": fl.text.allow_automatic_merge,
            "allow_mutation_retry": fl.text.allow_mutation_retry,
            "persist_contents_in_logs": fl.text.persist_contents_in_logs,
        },
        "backup_capacity": svc.editing_service.backup_manager.inspect_capacity(),
        "gui_typing_policies": {
            "require_verified_application": tg.require_verified_application,
            "require_verified_editable_control": tg.require_verified_editable_control,
            "allow_terminal_typing": tg.allow_terminal_typing,
            "allow_sensitive_field_typing": tg.allow_sensitive_field_typing,
            "allow_clipboard_fallback": tg.allow_clipboard_fallback,
            "preserve_clipboard": tg.preserve_clipboard,
            "allow_automatic_save": tg.allow_automatic_save,
            "stop_on_focus_loss": tg.stop_on_focus_loss,
        },
        "root_permissions": roots_summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect JARVIS Lite Part 4.3 text-editing & typing configuration.")
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    args = parser.parse_args(argv)
    rep = collect_text_tools_report()
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print("JARVIS Lite — Text Editing & GUI Typing Readiness")
        print(f"Text Editing Enabled : {rep['text_editing_enabled']}")
        print(f"GUI Typing Enabled   : {rep['gui_typing_enabled']}")
        print(f"Registered Tools     : {len(rep['registered_part43_tools'])}/{len(PART43_TOOL_IDS)}")
        print(f"Backups              : {rep['backup_capacity']}")
        for rname, perms in rep["root_permissions"].items():
            print(f"  Root {rname}: {perms}")
    return 0 if not rep["missing_part43_tools"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
