"""End-to-end integration tests for Part 4.2 commands, confirmation, negation, compound, and health."""

from __future__ import annotations

from dataclasses import replace

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from tests.fixtures.files.mutation_fixture_builder import (
    build_mutation_fixture,
    build_test_files_config,
)


def test_end_to_end_multilingual_commands_confirmation_and_guards(tmp_path) -> None:
    ws = build_mutation_fixture(tmp_path)
    cfg_files = build_test_files_config(desktop_write=True, documents_write=True, downloads_write=False)

    app = JarvisApplication()
    try:
        app.initialize()
        # Inject synthetic writable fixture config & resolver solely in memory for isolated test
        app._snapshot = replace(app._snapshot, config=replace(app._snapshot.config, files=cfg_files))  # type: ignore[arg-type]
        from jarvis_lite.tools.files import FileToolService

        svc = FileToolService(
            files_config=cfg_files,
            project_root=tmp_path,
            known_folder_resolver=ws.known_folder_resolver,
            home_dir=ws.home_dir,
            session_id=app.session_manager.session_id,
        )
        app.command_service._services["files"] = svc
        app.command_service._services["known_folder_resolver"] = ws.known_folder_resolver
        app.command_service._services["files_home_dir"] = ws.home_dir

        # 1. Hinglish folder creation
        r_fld = app.command_service.process_text("Desktop par Python Projects folder banao")
        assert r_fld.status == CommandResultStatus.SUCCESS
        assert (ws.desktop_dir / "Python Projects").is_dir()

        # 2. Nested Hinglish file creation inside existing folder
        r_nest = app.command_service.process_text("Desktop ke Python Projects folder mein hello.md banao")
        assert r_nest.status == CommandResultStatus.SUCCESS
        assert (ws.desktop_dir / "Python Projects" / "hello.md").stat().st_size == 0

        # 3. Quoted negative phrase inside filename preserved!
        r_quote = app.command_service.process_text('Create a file named "Do not delete.txt" in Documents')
        assert r_quote.status == CommandResultStatus.SUCCESS
        assert (ws.documents_dir / "Do not delete.txt").stat().st_size == 0

        # 4. Unquoted negation rejected cleanly without disk mutation
        r_neg = app.command_service.process_text("Desktop par BadFolder mat banao")
        assert r_neg.status == CommandResultStatus.INVALID_INPUT
        assert not (ws.desktop_dir / "BadFolder").exists()

        # 5. Compound destructive instruction rejected without creating anything
        r_comp = app.command_service.process_text(
            "Create a folder TempComp on Desktop, add ten files, run main.py and delete the old project."
        )
        assert r_comp.status == CommandResultStatus.INVALID_INPUT
        assert r_comp.error_code == "UNSUPPORTED_COMPOUND_COMMAND"
        assert not (ws.desktop_dir / "TempComp").exists()

        # 6. Snapshot search -> snapshot rename prompt -> confirmation
        r_find = app.command_service.process_text("Find text files in Documents")
        assert r_find.status == CommandResultStatus.SUCCESS
        r_ren_req = app.command_service.process_text("second file ka naam verified_doc.txt kar do")
        assert r_ren_req.status == CommandResultStatus.REQUIRES_CONFIRMATION
        r_ren_ok = app.command_service.process_text("confirm file rename")
        assert r_ren_ok.status == CommandResultStatus.SUCCESS
        assert (ws.documents_dir / "verified_doc.txt").is_file()

        # 7. Last mutation receipt accessible via command
        r_last = app.command_service.process_text("show last file operation")
        assert r_last.status == CommandResultStatus.SUCCESS
        assert r_last.data["has_last_mutation"] is True

        # 8. Check folder creation dry-run
        r_chk = app.command_service.process_text("check folder creation --dry-run")
        assert r_chk.status == CommandResultStatus.SUCCESS
    finally:
        app.shutdown()


def test_doctor_health_reports_file_mutations_component() -> None:
    report = run_health_check()
    ids = {c.identifier for c in report.components}
    assert "file_mutations" in ids
