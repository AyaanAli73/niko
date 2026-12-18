"""Parent-side isolated PDF worker launcher enforcing Windows Job Objects, deadlines, cancellation, and cleanup."""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from jarvis_lite.config.schema import DocumentsPdfConfig, PerformanceConfig
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import DocumentTarget
from jarvis_lite.tools.document_control.pdf.dependency import inspect_pdf_dependency
from jarvis_lite.tools.document_control.pdf.reader import (
    ImmutablePdfSnapshot,
    read_immutable_pdf_snapshot,
    verify_source_matches_snapshot,
)
from jarvis_lite.tools.document_control.pdf.resource_limits import (
    EffectivePdfLimits,
    WindowsJobObject,
    resolve_effective_pdf_limits,
)

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_WORKER_MODULE = "jarvis_lite.tools.document_control.pdf.worker"


def _minimal_worker_env() -> dict[str, str]:
    keep = ("SystemRoot", "WINDIR", "TEMP", "TMP", "PATH")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    pp_parts: list[str] = []
    if os.environ.get("PYTHONPATH"):
        pp_parts.append(os.environ["PYTHONPATH"])
    # Include workspace package root and venv site-packages so sys._base_executable resolves venv deps cleanly
    ws_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    if ws_root not in pp_parts:
        pp_parts.append(ws_root)
    venv_site = os.path.join(sys.prefix, "Lib", "site-packages")
    if os.path.isdir(venv_site) and venv_site not in pp_parts:
        pp_parts.append(venv_site)
    env["PYTHONPATH"] = os.pathsep.join(pp_parts)
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _terminate_owned_worker(proc: subprocess.Popen[bytes], job: WindowsJobObject | None) -> bool:
    """Terminate strictly the JARVIS-owned subprocess/job and verify exit."""
    try:
        if job is not None and job.is_active:
            job.terminate(1)
    except Exception:  # noqa: BLE001
        pass
    try:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=2.0)
    except Exception:  # noqa: BLE001
        pass
    return proc.poll() is not None


class PdfWorkerManager:
    """Orchestrates short-lived resource-bounded PDF workers (one concurrent worker by default)."""

    def __init__(
        self,
        *,
        pdf_config: DocumentsPdfConfig,
        perf_config: PerformanceConfig | None = None,
        dependency_inspector: Callable[[], dict[str, Any]] | None = None,
        job_factory: Callable[[int], WindowsJobObject] | None = None,
        worker_module: str = _WORKER_MODULE,
    ) -> None:
        self._cfg = pdf_config
        self._perf = perf_config
        self._dep_fn = dependency_inspector or inspect_pdf_dependency
        self._job_factory = job_factory or (lambda mem_bytes: WindowsJobObject(memory_limit_bytes=mem_bytes))
        self._worker_module = worker_module
        self._concurrency_sem = threading.Semaphore(max(1, int(pdf_config.max_concurrent_workers)))

    @property
    def limits(self) -> EffectivePdfLimits:
        return resolve_effective_pdf_limits(self._cfg, perf_cfg=self._perf)

    def execute_operation(
        self,
        *,
        target: DocumentTarget,
        operation: str,
        arguments: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        cancel_token: threading.Event | None = None,
        skip_dep_check_if_custom_worker: bool = False,
    ) -> tuple[dict[str, Any], ImmutablePdfSnapshot, bool, float, bool]:
        """Run isolated PDF operation; returns (payload_dict, snapshot, source_matches, duration_ms, controls_active)."""
        if not skip_dep_check_if_custom_worker and self._worker_module == _WORKER_MODULE:
            dep = self._dep_fn()
            if not dep.get("available"):
                raise DocumentControlError(
                    "PDF_DEPENDENCY_UNAVAILABLE",
                    "Local PDF extraction package 'pypdf' is not installed. Document opening remains available.",
                    remediation="Install optional requirements/documents.txt ('pypdf==7.3.1') if authorized.",
                )

        if cancel_token is not None and cancel_token.is_set():
            raise DocumentControlError("CANCELLED", "PDF processing cancelled before worker startup.")

        eff = self.limits
        snapshot = read_immutable_pdf_snapshot(target, max_input_bytes=eff.max_input_bytes)

        req_timeout = eff.worker_timeout_seconds if timeout_seconds is None else min(float(timeout_seconds), eff.max_worker_timeout_seconds)
        t0 = time.monotonic()

        if not self._concurrency_sem.acquire(timeout=min(req_timeout, 5.0)):
            raise DocumentControlError("PDF_WORKER_START_FAILED", "Another bounded PDF worker is already active.")

        job: WindowsJobObject | None = None
        proc: subprocess.Popen[bytes] | None = None
        controls_active = False

        try:
            # On Windows venvs, sys.executable is venvlauncher.exe which spawns a 2nd python process;
            # sys._base_executable invokes CPython directly so ActiveProcessLimit=1 holds strictly.
            worker_exe = getattr(sys, "_base_executable", None) or sys.executable
            cmd = [worker_exe, "-m", self._worker_module]
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    shell=False,
                    env=_minimal_worker_env(),
                    creationflags=_CREATE_NO_WINDOW,
                    close_fds=True,
                )
            except OSError as exc:
                raise DocumentControlError("PDF_WORKER_START_FAILED", f"Failed to start PDF worker: {type(exc).__name__}") from exc

            # Worker is blocked waiting on stdin before receiving any bytes or loading pypdf:
            # enforce Job Object memory/process controls BEFORE streaming untrusted PDF bytes!
            if platform.system() == "Windows":
                try:
                    job = self._job_factory(eff.worker_memory_limit_bytes)
                    job.create_and_configure()
                    proc_handle = getattr(proc, "_handle", None)
                    if proc_handle is None:
                        raise DocumentControlError("PDF_WORKER_RESOURCE_CONTROL_FAILED", "Child process handle unavailable.")
                    job.assign_process_handle(int(proc_handle))
                    controls_active = True
                except DocumentControlError as exc:
                    _terminate_owned_worker(proc, job)
                    if eff.require_worker_resource_controls:
                        raise
                    _ = exc
                    controls_active = False

            header = {
                "operation": operation,
                "document_id": target.document_id,
                "limits": eff.to_dict(),
                "pdf_length": snapshot.size_bytes,
                **(arguments or {}),
            }
            header_bytes = (json.dumps(header, ensure_ascii=False) + "\n").encode("utf-8")

            assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

            # Bounded reader threads prevent pipe blocking and cap stdout/stderr size strictly
            stdout_chunks: list[bytes] = []
            stderr_chunks: list[bytes] = []
            stdout_overflow = {"flag": False}

            def _read_stream(stream: Any, bucket: list[bytes], limit: int, overflow_box: dict[str, bool] | None) -> None:
                tot = 0
                while True:
                    blk = stream.read(32768)
                    if not blk:
                        break
                    tot += len(blk)
                    if tot > limit:
                        if overflow_box is not None:
                            overflow_box["flag"] = True
                        break
                    bucket.append(blk)

            t_out = threading.Thread(
                target=_read_stream,
                args=(proc.stdout, stdout_chunks, eff.max_stdout_bytes, stdout_overflow),
                daemon=True,
            )
            t_err = threading.Thread(
                target=_read_stream,
                args=(proc.stderr, stderr_chunks, 16384, None),
                daemon=True,
            )
            t_out.start()
            t_err.start()

            try:
                proc.stdin.write(header_bytes)
                proc.stdin.write(snapshot.raw_bytes)
                proc.stdin.flush()
                proc.stdin.close()
            except OSError:
                pass

            deadline = t0 + max(0.2, req_timeout)
            timed_out = False
            cancelled = False

            while proc.poll() is None:
                if cancel_token is not None and cancel_token.is_set():
                    cancelled = True
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                if stdout_overflow["flag"]:
                    break
                time.sleep(0.03)

            if cancelled:
                cleaned = _terminate_owned_worker(proc, job)
                if not cleaned:
                    raise DocumentControlError("PDF_WORKER_CLEANUP_UNVERIFIED", "PDF worker cancellation cleanup could not be verified.")
                raise DocumentControlError("CANCELLED", "PDF processing cancelled cleanly and worker stopped.")

            if timed_out:
                cleaned = _terminate_owned_worker(proc, job)
                if not cleaned:
                    raise DocumentControlError("PDF_WORKER_CLEANUP_UNVERIFIED", "PDF worker timed out and termination could not be verified.")
                raise DocumentControlError(
                    "PDF_PROCESSING_TIMEOUT",
                    f"PDF processing did not finish within {req_timeout:.1f}s timeout; worker terminated.",
                )

            if stdout_overflow["flag"]:
                _terminate_owned_worker(proc, job)
                raise DocumentControlError("PDF_WORKER_PROTOCOL_ERROR", "Worker response exceeded maximum bounded output size.")

            t_out.join(timeout=1.5)
            t_err.join(timeout=1.0)
            rc = proc.poll()
            raw_out = b"".join(stdout_chunks).strip()
            peak_mem = job.query_peak_memory_bytes() if job is not None else None

            if not raw_out:
                # Check Windows memory exhaustion exit codes or MemoryError signal carefully
                raw_err = b"".join(stderr_chunks).decode("utf-8", errors="ignore")
                if (peak_mem is not None and peak_mem >= int(eff.worker_memory_limit_bytes * 0.9)) or "MemoryError" in raw_err:
                    raise DocumentControlError(
                        "PDF_MEMORY_LIMIT_REACHED",
                        "PDF processing exceeded configured worker memory limit.",
                    )
                raise DocumentControlError(
                    "PDF_WORKER_PROTOCOL_ERROR",
                    f"PDF worker exited unexpectedly (returncode={rc}) without returning a valid response.",
                )

            try:
                parsed = json.loads(raw_out.decode("utf-8", errors="strict"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise DocumentControlError("PDF_WORKER_PROTOCOL_ERROR", "PDF worker returned invalid JSON output.") from exc

            if not isinstance(parsed, dict) or "ok" not in parsed:
                raise DocumentControlError("PDF_WORKER_PROTOCOL_ERROR", "PDF worker response failed schema verification.")

            if not parsed["ok"]:
                err_d = parsed.get("error") or {}
                raise DocumentControlError(
                    str(err_d.get("error_code") or "PDF_PARSE_FAILED"),
                    str(err_d.get("message") or "PDF parsing failed inside worker."),
                )

            data = parsed.get("data")
            if not isinstance(data, dict):
                raise DocumentControlError("PDF_WORKER_PROTOCOL_ERROR", "PDF worker payload missing 'data' object.")

            duration_ms = round((time.monotonic() - t0) * 1000.0, 2)
            source_ok = verify_source_matches_snapshot(target, snapshot)
            return data, snapshot, source_ok, duration_ms, controls_active
        finally:
            if proc is not None and proc.poll() is None:
                _terminate_owned_worker(proc, job)
            if job is not None:
                job.close()
            self._concurrency_sem.release()
