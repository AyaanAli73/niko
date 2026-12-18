"""Mandatory Part 4.2 security regression checks."""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import deep_merge
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import ToolRequest, TrustedInputSource
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


def test_config_forbids_overwrite_recursive_mkdir_cross_move_and_retries() -> None:
    for key, bad_val in (
        ("allow_overwrite", True),
        ("allow_recursive_parent_creation", True),
        ("allow_cross_directory_move", True),
        ("allow_remote_mutations", True),
        ("require_rename_confirmation", False),
        ("max_mutation_retries", 1),
        ("persist_mutation_history", True),
    ):
        bad = deep_merge(DEFAULT_CONFIG_DICT, {"files": {"mutations": {key: bad_val}}})
        issues = validate_config_dict(bad, raise_on_error=False)
        assert any(i.code == "SECURITY_POLICY_VIOLATION" for i in issues), f"Expected violation for {key}={bad_val}"


@pytest.mark.security
def test_registry_has_zero_delete_copy_move_or_arbitrary_write_tools() -> None:
    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    ids = {t.tool_id for t in reg.list_tools()}
    for forbidden in ("files.delete", "files.delete_file", "files.delete_folder", "files.copy", "files.move", "files.write"):
        assert forbidden not in ids


@pytest.mark.security
def test_local_ai_caller_cannot_bypass_write_guard_or_overwrite_or_forge_confirmation(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg_files = build_test_files_config(desktop_write=True, downloads_write=False, downloads_approved=True)
    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    exe = ToolExecutor(reg)

    from jarvis_lite.config.manager import ConfigurationManager

    snap = ConfigurationManager().load()
    snap = replace(snap, config=replace(snap.config, files=cfg_files))

    ctx = create_trusted_context(
        input_source=TrustedInputSource.LOCAL_AI,
        session_id="sec-ai",
        config_snapshot=snap,
        services={
            "known_folder_resolver": ws.known_folder_resolver,
            "files_home_dir": ws.home_dir,
        },
    )

    # 1. Read-approved Downloads must deny AI write requests
    ro_res = exe.execute(
        ToolRequest(tool_id="files.create_file", arguments={"root": "downloads", "name": "hacked.txt"}),
        ctx,
    )
    assert ro_res.status.value == "failed"
    assert ro_res.error_code == "FILE_WRITE_PERMISSION_DENIED"
    assert not (ws.downloads_dir / "hacked.txt").exists()

    # 2. Overwrite=true rejected even on writable Desktop
    ow_res = exe.execute(
        ToolRequest(
            tool_id="files.create_file",
            arguments={"root": "desktop", "name": "existing.txt", "overwrite": True},
        ),
        ctx,
    )
    assert ow_res.status.value == "failed"
    assert (ws.desktop_dir / "existing.txt").read_bytes() == b"EXISTING_CONTENT_DO_NOT_OVERWRITE"

    # 3. Forged confirmation_reference rejected cleanly on rename
    forged = exe.execute(
        ToolRequest(
            tool_id="files.rename_file",
            arguments={"root": "desktop", "source_relative_path": "rename_me.txt", "new_name": "forged.txt"},
            confirmation_reference="forged-token-0000",
        ),
        ctx,
    )
    assert forged.status.value == "failed"
    assert forged.error_code in {"CONFIRMATION_INVALID", "CONFIRMATION_REQUIRED"}
    assert (ws.desktop_dir / "rename_me.txt").exists()


@pytest.mark.security
def test_mutation_logs_omit_private_filenames_and_paths(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg_files = build_test_files_config(desktop_write=True)
    from jarvis_lite.tools.files import FileToolService

    svc = FileToolService(
        files_config=cfg_files,
        project_root=tmp_path,
        known_folder_resolver=ws.known_folder_resolver,
        home_dir=ws.home_dir,
    )
    secret_name = "UltraPrivateMedicalReport.txt"

    captured_msgs: list[str] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured_msgs.append(record.getMessage())

    mut_logger = logging.getLogger("jarvis_lite.files.mutations")
    handler = _ListHandler(level=logging.INFO)
    prev_level = mut_logger.level
    mut_logger.setLevel(logging.INFO)
    mut_logger.addHandler(handler)
    try:
        svc.create_file(root="desktop", name=secret_name)
    finally:
        mut_logger.removeHandler(handler)
        mut_logger.setLevel(prev_level)

    text_logs = "\n".join(captured_msgs)
    assert "operation=create_file" in text_logs
    assert secret_name not in text_logs
    assert str(ws.desktop_dir) not in text_logs
