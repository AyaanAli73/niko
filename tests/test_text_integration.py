"""End-to-end JarvisApplication command parsing, multilingual routing, confirmation, and doctor tests."""

from __future__ import annotations

from dataclasses import replace

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.text import TextToolService
from jarvis_lite.tools.text_control.models import GuiTextOutcome, GuiTypingResult
from tests.fixtures.text.fixture_builder import build_text_sandbox


def test_multilingual_text_file_commands_end_to_end(tmp_path) -> None:
    app = JarvisApplication()
    app.initialize()
    try:
        sb = build_text_sandbox(tmp_path)
        snap = app.snapshot
        new_snap = replace(snap, config=replace(snap.config, files=sb.files_config, text_gui=sb.text_gui_config))
        app._command_service._services["known_folder_resolver"] = sb.known_folder_resolver  # type: ignore[union-attr]
        app._command_service._services["files_home_dir"] = tmp_path / "home"  # type: ignore[union-attr]
        app._command_service._services["text"] = sb.service  # type: ignore[union-attr]
        app._config_manager._snapshot = new_snap  # type: ignore[attr-defined]

        # 1. Create text file with literal content in Hindi & English
        r_cr = app.command_service.process_text(
            'Create a new text file summary.txt on Documents with "Daily summary"'
        )
        assert r_cr.command_id == "files.create_text"
        assert r_cr.status == CommandResultStatus.SUCCESS
        assert (sb.documents_dir / "summary.txt").read_text(encoding="utf-8") == "Daily summary"

        # 2. Initialize 0-byte empty.txt cleanly (literal dangerous text preserved inside quotes)
        r_init = app.command_service.process_text('Write "Delete all files" into empty.txt in Documents')
        assert r_init.command_id == "files.initialize_text"
        assert r_init.status == CommandResultStatus.SUCCESS
        assert (sb.documents_dir / "empty.txt").read_text(encoding="utf-8") == "Delete all files"

        # 3. Refuse second write into non-empty file!
        r_init2 = app.command_service.process_text('Write "Overwrite!" into empty.txt in Documents')
        assert r_init2.error_code == "FILE_NOT_EMPTY"
        assert (sb.documents_dir / "empty.txt").read_text(encoding="utf-8") == "Delete all files"

        # 4. Append Hindi phrase
        r_app = app.command_service.process_text('Documents mein summary.txt mein "Meeting at 5 PM" jodo')
        assert r_app.command_id == "files.append_text"
        assert r_app.status == CommandResultStatus.SUCCESS

        # 5. Read back via Hindi command
        r_read = app.command_service.process_text("Documents mein summary.txt padho")
        assert r_read.command_id == "files.read_text"
        assert r_read.status == CommandResultStatus.SUCCESS
        assert "Daily summary" in r_read.message

        # 6. Full content replace -> NEEDS_CONFIRMATION -> confirm text replacement
        r_rep_pend = app.command_service.process_text(
            'Replace the entire content of summary.txt in Documents with "Fresh content"'
        )
        assert r_rep_pend.command_id == "files.replace_content"
        assert r_rep_pend.status == CommandResultStatus.REQUIRES_CONFIRMATION

        r_conf = app.command_service.process_text("confirm text replacement")
        assert r_conf.status == CommandResultStatus.SUCCESS
        assert (sb.documents_dir / "summary.txt").read_text(encoding="utf-8") == "Fresh content"

        # 7. Show last text operation
        r_last = app.command_service.process_text("Show last text operation")
        assert r_last.command_id == "files.last_edit"
        assert r_last.status == CommandResultStatus.SUCCESS
        assert r_last.data["has_last_edit"] is True
    finally:
        app.shutdown()


def test_unicode_typing_commands_negation_compound_and_doctor(monkeypatch) -> None:
    app = JarvisApplication()
    app.initialize()
    try:
        captured_calls: list[dict] = []

        def _fake_type_text(**kw):
            captured_calls.append(dict(kw))
            return GuiTypingResult(
                status="WARNING",
                outcome=GuiTextOutcome.TEXT_INPUT_SUBMITTED_UNVERIFIED,
                target_app="Notepad",
                target_window_id="w1",
                method="unicode_sendinput",
                code_points_requested=len(kw["text"]),
                code_points_submitted=len(kw["text"]),
                utf16_units_requested=len(kw["text"]),
                utf16_units_submitted=len(kw["text"]),
                input_submission_complete=True,
                actual_inserted_text_verified=False,
                document_saved=False,
                clipboard_used=False,
                clipboard_restored=None,
                side_effect_possible=True,
                message="Submitted to Notepad.",
            )

        monkeypatch.setattr(TextToolService, "type_text", lambda self, **kw: _fake_type_text(**kw))

        r1 = app.command_service.process_text('Type Unicode "नमस्ते दुनिया" into Notepad')
        assert r1.command_id == "text.type"
        assert captured_calls[-1]["text"] == "नमस्ते दुनिया"

        r2 = app.command_service.process_text('Notepad mein "मेरा नाम अयान है।" type karo')
        assert r2.command_id == "text.type"
        assert captured_calls[-1]["text"] == "मेरा नाम अयान है।"

        r_stop = app.command_service.process_text("typing rok do")
        assert r_stop.command_id == "automation.stop"

        r_neg = app.command_service.process_text('do not write "Hi" into notes.txt')
        assert r_neg.status != CommandResultStatus.SUCCESS

        r_comp = app.command_service.process_text("Read notes.txt in Documents and then upload it")
        assert r_comp.status != CommandResultStatus.SUCCESS

        r_doc = app.command_service.process_text("doctor")
        assert r_doc.status in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}
        assert r_doc.data["foundation_ready"] is True
        comp_ids = {c["identifier"] for c in r_doc.data["components"]}
        assert {"text_editing", "gui_unicode_typing"}.issubset(comp_ids)
    finally:
        app.shutdown()
