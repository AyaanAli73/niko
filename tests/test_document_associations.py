"""Tests for Part 4.4 Windows file-association verification and viewer resolution safety."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.config.schema import DocumentsConfig
from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
    ApplicationDiscoveryResult,
    DiscoveryAvailability,
)
from jarvis_lite.tools.document_control.associations import (
    RegisteredHandlerInfo,
    verify_registered_handler_policy,
)
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import DocumentType
from jarvis_lite.tools.document_control.viewer_registry import DocumentViewerRegistry


class _StubAppRegistry:
    def __init__(self, available: dict[str, Path]) -> None:
        self._available = available

    def get(self, app_id: str) -> ApplicationDefinition | None:
        if app_id not in self._available:
            return None
        exe = self._available[app_id].name
        return ApplicationDefinition(
            app_id=app_id,
            display_name=app_id.replace("_", " ").title(),
            category=ApplicationCategory.BROWSER if "edge" in app_id or "chrome" in app_id else ApplicationCategory.SYSTEM_UTILITY,
            aliases=(app_id,),
            expected_executable_names=(exe,),
            expected_process_names=(exe,),
        )

    def discover_one(self, app_id: str, force_refresh: bool = False) -> ApplicationDiscoveryResult | None:
        _ = force_refresh
        if app_id not in self._available:
            return None
        p = self._available[app_id]
        return ApplicationDiscoveryResult(
            app_id=app_id,
            availability=DiscoveryAvailability.AVAILABLE,
            executable_path=str(p),
            discovery_source="stub",
        )


def test_approved_pdf_and_text_associations_pass_verification(tmp_path: Path) -> None:
    edge_exe = tmp_path / "msedge.exe"
    notepad_exe = tmp_path / "notepad.exe"
    edge_exe.write_bytes(b"")
    notepad_exe.write_bytes(b"")

    ok_pdf, _ = verify_registered_handler_policy(
        doc_type=DocumentType.PDF,
        handler=RegisteredHandlerInfo(".pdf", str(edge_exe), "Microsoft Edge", "MSEdgePDF", "shlwapi_assocquery"),
    )
    assert ok_pdf is True

    ok_txt, _ = verify_registered_handler_policy(
        doc_type=DocumentType.PLAIN_TEXT,
        handler=RegisteredHandlerInfo(".txt", str(notepad_exe), "Notepad", "txtfile", "shlwapi_assocquery"),
    )
    assert ok_txt is True

    # Modern AppX Store UWP ProgID where executable_path may be omitted by AssocQueryStringW
    ok_uwp, _ = verify_registered_handler_policy(
        doc_type=DocumentType.PDF,
        handler=RegisteredHandlerInfo(".pdf", None, "Microsoft Edge", "AppXd4nrz8ff68srnhf9t5a8sbjyar1cr723", "winreg_progid"),
    )
    assert ok_uwp is True


def test_forbidden_script_and_unknown_handlers_fail_verification(tmp_path: Path) -> None:
    for bad_exe in ("powershell.exe", "cmd.exe", "wscript.exe", "mshta.exe", "python.exe", "unknown_viewer.exe"):
        fake_path = tmp_path / bad_exe
        fake_path.write_bytes(b"")
        ok, reason = verify_registered_handler_policy(
            doc_type=DocumentType.PDF,
            handler=RegisteredHandlerInfo(".pdf", str(fake_path), "Suspicious", "CustomProgId", "shlwapi_assocquery"),
        )
        assert ok is False
        assert reason


def test_source_code_blocks_registered_association_and_allows_explicit_editor(tmp_path: Path) -> None:
    notepad_exe = tmp_path / "notepad.exe"
    notepad_exe.write_bytes(b"")
    reg = DocumentViewerRegistry(
        app_registry=_StubAppRegistry({"notepad": notepad_exe}),  # type: ignore[arg-type]
        assoc_probe_fn=lambda ext: RegisteredHandlerInfo(ext, None, None, None, "none"),
    )

    docs_cfg = DocumentsConfig()
    # Direct policy guard strictly forbids OS association opening for SOURCE_CODE
    ok_src, _ = verify_registered_handler_policy(
        doc_type=DocumentType.SOURCE_CODE,
        handler=RegisteredHandlerInfo(".py", str(notepad_exe), "Python", "Python.File", "shlwapi_assocquery"),
    )
    assert ok_src is False

    # ViewerRegistry forces explicit approved editor (never ShellExecute association) for SOURCE_CODE
    forced_editor = reg.resolve_viewer(
        doc_type=DocumentType.SOURCE_CODE, extension=".py", requested_viewer=None, docs_config=docs_cfg
    )
    assert forced_editor.mode == "explicit_viewer"
    assert forced_editor.requires_shellexecute is False
    assert forced_editor.app_id == "notepad"

    explicit = reg.resolve_viewer(
        doc_type=DocumentType.SOURCE_CODE, extension=".py", requested_viewer="notepad", docs_config=docs_cfg
    )
    assert explicit.app_id == "notepad"
    assert explicit.mode == "explicit_viewer"
    assert explicit.executable_path == notepad_exe


def test_unverified_pdf_association_blocks_default_open_when_require_verified_handler(tmp_path: Path) -> None:
    docs_cfg = DocumentsConfig()
    reg = DocumentViewerRegistry(
        app_registry=_StubAppRegistry({}),  # type: ignore[arg-type]
        assoc_probe_fn=lambda ext: RegisteredHandlerInfo(
            ext, "powershell.exe", "PowerShell", "PSHandler", "shlwapi_assocquery"
        ),
    )
    with pytest.raises(DocumentControlError) as exc_bad:
        reg.resolve_viewer(doc_type=DocumentType.PDF, extension=".pdf", requested_viewer=None, docs_config=docs_cfg)
    assert exc_bad.value.error_code == "DOCUMENT_ASSOCIATION_UNVERIFIED"
