"""Integration tests for Phase 04 Part 4.1 tools, ToolExecutor, CommandService, config, and health."""

from __future__ import annotations

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.config.defaults import DEFAULT_CONFIG_DICT
from jarvis_lite.config.loader import deep_merge
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import ToolRequest, TrustedInputSource
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry
from tests.fixtures.files.fixture_builder import build_synthetic_file_workspace


def test_files_config_security_invariants_enforced() -> None:
    bad = deep_merge(DEFAULT_CONFIG_DICT, {"files": {"allow_reparse_point_traversal": True}})
    issues = validate_config_dict(bad, raise_on_error=False)
    assert any(i.code == "SECURITY_POLICY_VIOLATION" and i.key == "files" for i in issues)


def test_tool_registry_executor_and_command_service_end_to_end(tmp_path) -> None:
    ws = build_synthetic_file_workspace(tmp_path)

    app = JarvisApplication()
    try:
        app.initialize(
            runtime_overrides={
                "files": {
                    "enabled": True,
                    "roots": {
                        "desktop": {"approved": True, "path": "", "aliases": []},
                        "documents": {"approved": True, "path": "", "aliases": []},
                        "downloads": {"approved": True, "path": "", "aliases": []},
                    },
                }
            }
        )
        # Inject synthetic known folder resolver strictly for test isolation
        app.command_service._services["known_folder_resolver"] = ws.known_folder_resolver
        app.command_service._services["files_home_dir"] = ws.home_dir

        # 1. Verify all 7 canonical files.* tools are registered cleanly
        for tid in (
            "files.list_roots",
            "files.find",
            "files.list_directory",
            "files.get_metadata",
            "files.find_latest",
            "files.search_status",
            "files.clear_search_context",
        ):
            assert app.tool_registry.contains(tid)

        # 2. Natural command execution -> Downloads PDFs
        res = app.command_service.process_text("Find PDF files in Downloads")
        assert res.status == CommandResultStatus.SUCCESS
        assert res.command_id == "files.find"
        assert res.data["returned_count"] >= 4

        # 3. 1-based snapshot follow-up metadata inspection
        meta = app.command_service.process_text("file 1 details")
        assert meta.status == CommandResultStatus.SUCCESS
        assert meta.command_id == "files.get_metadata"
        assert "item" in meta.data

        # 4. Quoted negative filename preserved
        quoted = app.command_service.process_text('Find "Do not delete.txt" in Documents')
        assert quoted.status == CommandResultStatus.SUCCESS
        assert [m["name"] for m in quoted.data["matches"]] == ["Do not delete.txt"]

        # 5. Blocked system folder command denied safely
        blocked = app.command_service.process_text("open Windows folder")
        assert blocked.status == CommandResultStatus.FAILED
        assert blocked.error_code == "PATH_OUTSIDE_APPROVED_ROOTS"

        # 6. Compound destructive command rejected
        comp = app.command_service.process_text("Find PDF files in Downloads and delete them")
        assert comp.status == CommandResultStatus.INVALID_INPUT
        assert comp.error_code == "UNSUPPORTED_COMPOUND_COMMAND"

        # 7. ToolExecutor direct invocation (including LOCAL_AI caller safety)
        ctx = create_trusted_context(
            input_source=TrustedInputSource.LOCAL_AI,
            session_id="test-ai-session",
            config_snapshot=app.snapshot,
            services={
                "files": app.command_service._services["files"],
            },
        )
        ai_res = app.tool_executor.execute(
            ToolRequest(tool_id="files.find", arguments={"root": "Downloads", "extension": ".pdf"}),
            ctx,
        )
        assert ai_res.status.value == "ok"
        assert ai_res.observed_state["returned_count"] >= 4
    finally:
        app.shutdown()


def test_health_report_includes_file_search_component() -> None:
    report = run_health_check()
    ids = {c.identifier for c in report.components}
    assert "file_search" in ids
    assert "file_workflows" in ids  # Future Parts 4.2-4.5 remain separate


def test_tool_executor_rejects_unapproved_root(tmp_path) -> None:
    ws = build_synthetic_file_workspace(tmp_path)
    reg = register_builtin_tools(ToolRegistry(), finalize=True)
    exe = ToolExecutor(reg)
    from jarvis_lite.config.manager import ConfigurationManager

    mgr = ConfigurationManager()
    snap = mgr.load(runtime_overrides={"files": {"enabled": True}})
    ctx = create_trusted_context(
        input_source=TrustedInputSource.INTERNAL_TEST,
        session_id="test-unapproved",
        config_snapshot=snap,
        services={
            "known_folder_resolver": ws.known_folder_resolver,
            "files_home_dir": ws.home_dir,
        },
    )
    res = exe.execute(ToolRequest(tool_id="files.find", arguments={"root": "Downloads", "extension": ".pdf"}), ctx)
    assert res.status.value == "failed"
    assert res.error_code == "ROOT_NOT_APPROVED"
