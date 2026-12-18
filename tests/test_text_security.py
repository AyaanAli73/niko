"""Mandatory Part 4.3 security regression checks across filesystem text editing, logs, GUI typing, and config."""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest

from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import deep_merge
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import ToolRequest, TrustedInputSource
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry
from tests.fixtures.text.fixture_builder import build_text_sandbox


def test_config_rejects_unsafe_text_and_gui_typing_overrides() -> None:
    for bad_key, bad_val in (
        ("allow_automatic_merge", True),
        ("allow_mutation_retry", True),
        ("persist_contents_in_logs", True),
        ("require_content_version_check", False),
        ("require_replacement_confirmation", False),
        ("require_verified_backup", False),
    ):
        cfg = deep_merge(DEFAULT_CONFIG_DICT, {"files": {"text": {bad_key: bad_val}}})
        issues = validate_config_dict(cfg, raise_on_error=False)
        assert any(i.code == "SECURITY_POLICY_VIOLATION" for i in issues), f"Expected violation for files.text.{bad_key}"

    for bad_gui_key, bad_val in (
        ("allow_terminal_typing", True),
        ("allow_sensitive_field_typing", True),
        ("allow_automatic_save", True),
        ("require_verified_application", False),
        ("require_verified_editable_control", False),
    ):
        cfg = deep_merge(DEFAULT_CONFIG_DICT, {"text_gui": {bad_gui_key: bad_val}})
        issues = validate_config_dict(cfg, raise_on_error=False)
        assert any(i.code == "SECURITY_POLICY_VIOLATION" for i in issues), f"Expected violation for text_gui.{bad_gui_key}"


@pytest.mark.security
def test_read_permission_never_authorizes_write_and_default_roots_deny_all(tmp_path) -> None:
    sb = build_text_sandbox(
        tmp_path,
        documents_approved=True,
        documents_read=True,
        documents_init=False,
        documents_append=False,
        documents_edit=False,
        documents_replace=False,
    )
    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    exe = ToolExecutor(reg)
    snap = ConfigurationManager().load()
    snap = replace(snap, config=replace(snap.config, files=sb.files_config, text_gui=sb.text_gui_config))

    ctx = create_trusted_context(
        input_source=TrustedInputSource.CLI_INTERACTIVE,
        session_id="sec-txt",
        config_snapshot=snap,
        services={
            "known_folder_resolver": sb.known_folder_resolver,
            "files_home_dir": tmp_path / "home",
            "text": sb.service,
        },
    )

    read_out = exe.execute(
        ToolRequest(tool_id="files.read_text", arguments={"root": "documents", "relative_path": "utf8.txt"}),
        ctx,
    )
    assert read_out.status.value == "ok"

    for tid, args in (
        ("files.append_text", {"root": "documents", "relative_path": "utf8.txt", "text": "x"}),
        ("files.replace_text", {"root": "documents", "relative_path": "utf8.txt", "old_text": "Alpha", "new_text": "Beta", "occurrence": "first"}),
        ("files.replace_content", {"root": "documents", "relative_path": "utf8.txt", "text": "wipe"}),
    ):
        res = exe.execute(ToolRequest(tool_id=tid, arguments=args), ctx)
        assert res.status.value == "failed"
        assert res.error_code in {"TEXT_WRITE_PERMISSION_DENIED", "TEXT_REPLACEMENT_PERMISSION_DENIED"}


@pytest.mark.security
def test_ai_caller_cannot_bypass_replace_confirmation_or_log_raw_text(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    exe = ToolExecutor(reg)
    snap = ConfigurationManager().load()
    snap = replace(snap, config=replace(snap.config, files=sb.files_config, text_gui=sb.text_gui_config))

    records: list[str] = []

    class _CapHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record.getMessage())

    txt_logger = logging.getLogger("jarvis_lite.files.text_editing")
    cap = _CapHandler()
    txt_logger.addHandler(cap)
    orig_lvl = txt_logger.level
    txt_logger.setLevel(logging.INFO)
    try:
        # AI caller blocked from disruptive files.replace_content without confirmation
        ai_ctx = create_trusted_context(
            input_source=TrustedInputSource.LOCAL_AI,
            session_id="sec-ai",
            config_snapshot=snap,
            services={"text": sb.service},
        )
        ai_res = exe.execute(
            ToolRequest(
                tool_id="files.replace_content",
                arguments={"root": "documents", "relative_path": "utf8.txt", "text": "TOP_SECRET_MARKER_XYZ"},
            ),
            ai_ctx,
        )
        assert ai_res.status.value in {"needs_confirmation", "failed"}
        assert ai_res.error_code == "CONFIRMATION_REQUIRED"

        # Normal append must not log raw secret text
        user_ctx = create_trusted_context(
            input_source=TrustedInputSource.CLI_INTERACTIVE,
            session_id="sec-user",
            config_snapshot=snap,
            services={"text": sb.service},
        )
        exe.execute(
            ToolRequest(
                tool_id="files.append_text",
                arguments={"root": "documents", "relative_path": "utf8.txt", "text": "SECRET_PHRASE_98765"},
            ),
            user_ctx,
        )
        joined = "\n".join(records)
        assert "SECRET_PHRASE_98765" not in joined
        assert "Alpha" not in joined
    finally:
        txt_logger.removeHandler(cap)
        txt_logger.setLevel(orig_lvl)


@pytest.mark.security
def test_overwrite_flag_and_clipboard_fallback_blocked_by_default(tmp_path) -> None:
    sb = build_text_sandbox(tmp_path)
    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    exe = ToolExecutor(reg)
    snap = ConfigurationManager().load()
    snap = replace(snap, config=replace(snap.config, files=sb.files_config, text_gui=sb.text_gui_config))
    ctx = create_trusted_context(
        input_source=TrustedInputSource.CLI_INTERACTIVE,
        session_id="sec-ov",
        config_snapshot=snap,
        services={"text": sb.service},
    )
    res_ov = exe.execute(
        ToolRequest(
            tool_id="files.create_text",
            arguments={"root": "documents", "name": "new.txt", "text": "hi", "overwrite": True},
        ),
        ctx,
    )
    assert res_ov.status.value == "failed"
    assert res_ov.error_code == "DESTINATION_ALREADY_EXISTS"

    res_clip = exe.execute(
        ToolRequest(
            tool_id="text.type",
            arguments={"target": "notepad", "text": "hi", "use_clipboard_fallback": True},
        ),
        ctx,
    )
    assert res_clip.status.value == "failed"
    assert res_clip.error_code == "CLIPBOARD_PRESERVATION_UNSUPPORTED"
