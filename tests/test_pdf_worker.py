"""Subprocess fault-injection, Windows Job Object limit, cancellation, and cleanup tests for PdfWorkerManager."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest

from jarvis_lite.config.schema import DocumentsPdfConfig
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.pdf.resource_limits import WindowsJobObject
from jarvis_lite.tools.document_control.pdf.worker_manager import PdfWorkerManager
from tests.fixtures.documents.fixture_builder import build_document_sandbox


def _write_fake_pypdf_pkg(pkg_root: Path) -> None:
    """Create a pure-stdlib minimal `pypdf` package inside a temp dir for isolated subprocess worker verification."""
    pypdf_dir = pkg_root / "pypdf"
    pypdf_dir.mkdir(parents=True, exist_ok=True)
    (pypdf_dir / "__init__.py").write_text(
        '''
class _Page:
    def __init__(self, text):
        self._t = text
        self.images = []
    def extract_text(self):
        return self._t
    def get(self, _k, default=None):
        return default

class PdfReader:
    def __init__(self, stream, strict=False):
        raw = stream.read()
        self.pdf_header = "%PDF-1.4"
        self.is_encrypted = b"/Encrypt" in raw
        self.metadata = {"/Title": "Fake Worker Doc", "/Author": "Subprocess"}
        self.pages = [_Page("Hello from isolated subprocess worker! Page 1"), _Page("Page 2 search target keyword")]
''',
        encoding="utf-8",
    )


def _write_fault_worker_module(pkg_root: Path, mod_name: str, body: str) -> None:
    pkg_root.mkdir(parents=True, exist_ok=True)
    (pkg_root / f"{mod_name}.py").write_text(body, encoding="utf-8")


def test_real_worker_subprocess_executes_with_job_object_and_fake_pypdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_site = tmp_path / "fake_site"
    _write_fake_pypdf_pkg(fake_site)
    old_pp = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv("PYTHONPATH", f"{fake_site}{os.pathsep}{old_pp}" if old_pp else str(fake_site))

    sb = build_document_sandbox(tmp_path / "sb")
    target = sb.service.target_resolver.resolve(operation="pdf_extract", root="downloads", relative_path="sample_text.pdf")
    mgr = PdfWorkerManager(
        pdf_config=DocumentsPdfConfig(extraction_enabled=True, require_worker_resource_controls=True),
        dependency_inspector=lambda: {"provider": "pypdf", "available": True, "version": "test"},
    )
    data, snap, src_ok, dur_ms, ctrl_ok = mgr.execute_operation(
        target=target,
        operation="extract_text",
        arguments={"page": 1},
    )
    assert src_ok is True
    assert ctrl_ok is True
    assert dur_ms >= 0.0
    assert snap.size_bytes > 0
    assert data["page_count"] == 2
    assert "Hello from isolated subprocess worker" in data["pages"][0]["text"]


def test_fault_injection_timeout_kills_worker_cleanly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fdir = tmp_path / "faults"
    _write_fault_worker_module(
        fdir,
        "sleepy_worker",
        "import sys, time\nsys.stdin.buffer.readline()\ntime.sleep(30)\n",
    )
    old_pp = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv("PYTHONPATH", f"{fdir}{os.pathsep}{old_pp}" if old_pp else str(fdir))

    sb = build_document_sandbox(tmp_path / "sb")
    target = sb.service.target_resolver.resolve(operation="pdf_extract", root="downloads", relative_path="sample_text.pdf")
    mgr = PdfWorkerManager(
        pdf_config=DocumentsPdfConfig(extraction_enabled=True, worker_timeout_seconds=1.0),
        worker_module="sleepy_worker",
    )
    with pytest.raises(DocumentControlError) as exc_to:
        mgr.execute_operation(target=target, operation="metadata", timeout_seconds=0.4, skip_dep_check_if_custom_worker=True)
    assert exc_to.value.error_code == "PDF_PROCESSING_TIMEOUT"


def test_fault_injection_mid_worker_cancellation_terminates_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fdir = tmp_path / "faults_c"
    _write_fault_worker_module(
        fdir,
        "cancel_worker",
        "import sys, time\nsys.stdin.buffer.readline()\ntime.sleep(20)\n",
    )
    old_pp = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv("PYTHONPATH", f"{fdir}{os.pathsep}{old_pp}" if old_pp else str(fdir))

    sb = build_document_sandbox(tmp_path / "sbc")
    target = sb.service.target_resolver.resolve(operation="pdf_extract", root="downloads", relative_path="sample_text.pdf")
    mgr = PdfWorkerManager(
        pdf_config=DocumentsPdfConfig(extraction_enabled=True, worker_timeout_seconds=10.0),
        worker_module="cancel_worker",
    )
    tok = threading.Event()
    threading.Timer(0.25, tok.set).start()

    with pytest.raises(DocumentControlError) as exc_c:
        mgr.execute_operation(target=target, operation="metadata", cancel_token=tok, skip_dep_check_if_custom_worker=True)
    assert exc_c.value.error_code == "CANCELLED"


def test_fault_injection_bad_json_oversized_stdout_crash_and_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fdir = tmp_path / "faults_p"
    _write_fault_worker_module(
        fdir,
        "badjson_worker",
        "import sys\nsys.stdin.buffer.readline()\nsys.stdout.write('{broken')\nsys.stdout.flush()\n",
    )
    _write_fault_worker_module(
        fdir,
        "crash_worker",
        "import sys\nsys.stdin.buffer.readline()\nsys.stderr.write('MemoryError simulated')\nsys.exit(1)\n",
    )
    _write_fault_worker_module(
        fdir,
        "flood_worker",
        "import sys\nsys.stdin.buffer.readline()\nsys.stdout.write('X' * 3000000)\nsys.stdout.flush()\n",
    )
    old_pp = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv("PYTHONPATH", f"{fdir}{os.pathsep}{old_pp}" if old_pp else str(fdir))

    sb = build_document_sandbox(tmp_path / "sbf")
    target = sb.service.target_resolver.resolve(operation="pdf_extract", root="downloads", relative_path="sample_text.pdf")

    for mod, exp_code in (
        ("badjson_worker", "PDF_WORKER_PROTOCOL_ERROR"),
        ("crash_worker", "PDF_MEMORY_LIMIT_REACHED"),
        ("flood_worker", "PDF_WORKER_PROTOCOL_ERROR"),
    ):
        mgr = PdfWorkerManager(
            pdf_config=DocumentsPdfConfig(extraction_enabled=True),
            worker_module=mod,
        )
        with pytest.raises(DocumentControlError) as exc:
            mgr.execute_operation(target=target, operation="metadata", skip_dep_check_if_custom_worker=True)
        assert exc.value.error_code == exp_code


def test_job_object_failure_aborts_when_required(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fdir = tmp_path / "faults_j"
    _write_fault_worker_module(
        fdir,
        "noop_worker",
        "import sys, json\nsys.stdin.buffer.readline()\nprint(json.dumps({'ok': True, 'data': {'page_count': 1}}))\n",
    )
    old_pp = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv("PYTHONPATH", f"{fdir}{os.pathsep}{old_pp}" if old_pp else str(fdir))

    sb = build_document_sandbox(tmp_path / "sbj")
    target = sb.service.target_resolver.resolve(operation="pdf_extract", root="downloads", relative_path="sample_text.pdf")

    class _FailingJob(WindowsJobObject):
        def create_and_configure(self) -> None:
            raise DocumentControlError("PDF_WORKER_RESOURCE_CONTROL_FAILED", "Simulated Job Object rejection.")

    mgr = PdfWorkerManager(
        pdf_config=DocumentsPdfConfig(extraction_enabled=True, require_worker_resource_controls=True),
        job_factory=lambda mem: _FailingJob(memory_limit_bytes=mem),
        worker_module="noop_worker",
    )
    with pytest.raises(DocumentControlError) as exc_j:
        mgr.execute_operation(target=target, operation="metadata", skip_dep_check_if_custom_worker=True)
    assert exc_j.value.error_code == "PDF_WORKER_RESOURCE_CONTROL_FAILED"


def test_source_file_modified_during_worker_sets_source_matches_snapshot_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fdir = tmp_path / "faults_m"
    _write_fault_worker_module(
        fdir,
        "slow_ok_worker",
        "import sys, json, time\nsys.stdin.buffer.readline()\ntime.sleep(0.2)\nprint(json.dumps({'ok': True, 'data': {'page_count': 1}}))\n",
    )
    old_pp = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv("PYTHONPATH", f"{fdir}{os.pathsep}{old_pp}" if old_pp else str(fdir))

    sb = build_document_sandbox(tmp_path / "sbm")
    target = sb.service.target_resolver.resolve(operation="pdf_extract", root="downloads", relative_path="sample_text.pdf")
    mgr = PdfWorkerManager(
        pdf_config=DocumentsPdfConfig(extraction_enabled=True),
        worker_module="slow_ok_worker",
    )

    def _mutate_target() -> None:
        time.sleep(0.08)
        target.resolved_target_path.write_bytes(b"%PDF-1.4\n% modified while reading\n%%EOF\n")

    t = threading.Thread(target=_mutate_target, daemon=True)
    t.start()
    _, _, src_ok, _, _ = mgr.execute_operation(target=target, operation="metadata", skip_dep_check_if_custom_worker=True)
    t.join(timeout=2.0)
    assert src_ok is False
