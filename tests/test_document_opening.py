"""Tests for safe Windows document launching, dry-run, verification honesty, and cancellation."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

import pytest

from jarvis_lite.tools.application_registry.models import ProcessRecord, WindowObservation
from jarvis_lite.tools.document_control.associations import RegisteredHandlerInfo
from jarvis_lite.tools.document_control.document_launcher import (
    RawLaunchResult,
    SafeDocumentLauncher,
)
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import DocumentLaunchOutcome, DocumentOpenOutcome
from jarvis_lite.tools.document_control.verification import verify_document_launch
from jarvis_lite.tools.document_control.viewer_registry import DocumentViewerRegistry
from tests.fixtures.documents.fixture_builder import build_document_sandbox
from tests.test_document_associations import _StubAppRegistry


@dataclass(frozen=True)
class _TitledWindowObservation(WindowObservation):
    title: str = ""


def test_open_document_dry_run_validates_without_launching(tmp_path: Path) -> None:
    calls: list[tuple[str, Path]] = []
    edge = tmp_path / "msedge.exe"
    edge.write_bytes(b"")
    viewers = DocumentViewerRegistry(
        app_registry=_StubAppRegistry({"microsoft_edge": edge}),  # type: ignore[arg-type]
        assoc_probe_fn=lambda ext: RegisteredHandlerInfo(ext, str(edge), "Microsoft Edge", "MSEdgePDF", "stub"),
    )
    launcher = SafeDocumentLauncher(
        shellexec_fn=lambda doc, parent: (calls.append(("shellexec", doc)), RawLaunchResult(True, 1001, True))[1],
        popen_fn=lambda exe, doc: (calls.append(("popen", doc)), RawLaunchResult(True, 1002, True))[1],
    )
    sb = build_document_sandbox(tmp_path / "sb", viewer_registry=viewers, launcher=launcher)

    res = sb.service.open_document(root="downloads", relative_path="sample_text.pdf", dry_run=True)
    assert isinstance(res, dict)
    assert res["dry_run"] is True
    assert res["outcome"] == DocumentOpenOutcome.DRY_RUN_COMPLETED.value
    assert calls == []


def test_shellexec_and_explicit_viewer_launch_verification_honesty(tmp_path: Path) -> None:
    calls: list[tuple[str, str]] = []
    edge = tmp_path / "msedge.exe"
    notepad = tmp_path / "notepad.exe"
    edge.write_bytes(b"")
    notepad.write_bytes(b"")
    viewers = DocumentViewerRegistry(
        app_registry=_StubAppRegistry({"microsoft_edge": edge, "notepad": notepad}),  # type: ignore[arg-type]
        assoc_probe_fn=lambda ext: RegisteredHandlerInfo(ext, str(edge), "Microsoft Edge", "MSEdgePDF", "stub"),
    )
    launcher = SafeDocumentLauncher(
        shellexec_fn=lambda doc, parent: (
            calls.append(("shellexec", doc.name)),
            RawLaunchResult(True, None, False, message="Activated in existing Edge instance"),
        )[1],
        popen_fn=lambda exe, doc: (
            calls.append(("popen", f"{exe.name}:{doc.name}")),
            RawLaunchResult(True, 4242, True, message="Started viewer"),
        )[1],
    )

    # Case 1: Existing viewer tab activation without spawned PID and no matching title -> DOCUMENT_ACTIVATION_REQUESTED
    def _verify_activation_only(**kwargs: object) -> DocumentLaunchOutcome:
        return verify_document_launch(
            target=kwargs["target"],  # type: ignore[arg-type]
            viewer=kwargs["viewer"],  # type: ignore[arg-type]
            raw=kwargs["raw"],  # type: ignore[arg-type]
            timeout_seconds=0.5,
            process_finder=lambda *a, **kw: [ProcessRecord(pid=111, name="msedge.exe", exe_path=str(edge))],
            window_finder=lambda pids: [_TitledWindowObservation(hwnd=9001, pid=111, is_visible=True, title="New Tab - Microsoft Edge")],
            sleep_fn=lambda _: None,
        )

    sb = build_document_sandbox(
        tmp_path / "sb1",
        viewer_registry=viewers,
        launcher=launcher,
        verify_launch_fn=_verify_activation_only,
    )
    out1 = sb.service.open_document(root="downloads", relative_path="sample_text.pdf")
    assert isinstance(out1, DocumentLaunchOutcome)
    assert out1.activation_accepted is True
    assert out1.window_observed is True
    assert out1.document_identity_verified is False
    assert out1.outcome == DocumentOpenOutcome.DOCUMENT_ACTIVATION_REQUESTED

    # Case 2: Explicit viewer launch with matching document window title -> DOCUMENT_OPEN_VERIFIED
    def _verify_title_match(**kwargs: object) -> DocumentLaunchOutcome:
        return verify_document_launch(
            target=kwargs["target"],  # type: ignore[arg-type]
            viewer=kwargs["viewer"],  # type: ignore[arg-type]
            raw=kwargs["raw"],  # type: ignore[arg-type]
            timeout_seconds=0.5,
            process_finder=lambda *a, **kw: [ProcessRecord(pid=4242, name="notepad.exe", exe_path=str(notepad))],
            window_finder=lambda pids: [_TitledWindowObservation(hwnd=9002, pid=4242, is_visible=True, title="notes.txt - Notepad")],
            sleep_fn=lambda _: None,
        )

    sb2 = build_document_sandbox(
        tmp_path / "sb2",
        viewer_registry=viewers,
        launcher=launcher,
        verify_launch_fn=_verify_title_match,
    )
    out2 = sb2.service.open_document(root="downloads", relative_path="notes.txt", viewer="notepad")
    assert isinstance(out2, DocumentLaunchOutcome)
    assert out2.outcome == DocumentOpenOutcome.DOCUMENT_OPEN_VERIFIED
    assert out2.document_identity_verified is True
    assert ("popen", "notepad.exe:notes.txt") in calls


def test_open_document_respects_cancellation_before_launch(tmp_path: Path) -> None:
    calls: list[str] = []
    edge = tmp_path / "msedge.exe"
    edge.write_bytes(b"")
    viewers = DocumentViewerRegistry(
        app_registry=_StubAppRegistry({"microsoft_edge": edge}),  # type: ignore[arg-type]
        assoc_probe_fn=lambda ext: RegisteredHandlerInfo(ext, str(edge), "Microsoft Edge", "MSEdgePDF", "stub"),
    )
    launcher = SafeDocumentLauncher(
        shellexec_fn=lambda doc, parent: (calls.append(doc.name), RawLaunchResult(True, 1, True))[1],
    )
    sb = build_document_sandbox(tmp_path / "sbc", viewer_registry=viewers, launcher=launcher)

    tok = threading.Event()
    tok.set()
    with pytest.raises(DocumentControlError) as exc_cancel:
        sb.service.open_document(root="downloads", relative_path="sample_text.pdf", cancel_token=tok)
    assert exc_cancel.value.error_code == "CANCELLED"
    assert calls == []
