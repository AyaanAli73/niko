"""Effective PDF worker budgets and native Windows Job Object memory/process isolation."""

from __future__ import annotations

import ctypes
import platform
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any

from jarvis_lite.config.schema import DocumentsPdfConfig, PerformanceConfig
from jarvis_lite.tools.document_control.errors import DocumentControlError

_MIB = 1024 * 1024
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
_JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
_JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


@dataclass(frozen=True)
class EffectivePdfLimits:
    max_input_bytes: int
    max_document_pages: int
    default_extract_pages: int
    max_pages_per_request: int
    max_characters_per_page: int
    max_total_characters: int
    max_search_matches: int
    max_snippet_characters: int
    worker_timeout_seconds: float
    max_worker_timeout_seconds: float
    worker_memory_limit_bytes: int
    require_worker_resource_controls: bool
    max_stdout_bytes: int = 2_097_152

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_input_bytes": self.max_input_bytes,
            "max_document_pages": self.max_document_pages,
            "default_extract_pages": self.default_extract_pages,
            "max_pages_per_request": self.max_pages_per_request,
            "max_characters_per_page": self.max_characters_per_page,
            "max_total_characters": self.max_total_characters,
            "max_search_matches": self.max_search_matches,
            "max_snippet_characters": self.max_snippet_characters,
            "worker_timeout_seconds": self.worker_timeout_seconds,
            "max_worker_timeout_seconds": self.max_worker_timeout_seconds,
            "worker_memory_limit_mib": self.worker_memory_limit_bytes // _MIB,
            "require_worker_resource_controls": self.require_worker_resource_controls,
            "max_stdout_bytes": self.max_stdout_bytes,
        }


def resolve_effective_pdf_limits(
    pdf_cfg: DocumentsPdfConfig,
    *,
    perf_cfg: PerformanceConfig | None = None,
) -> EffectivePdfLimits:
    """Adapt PDF extraction & worker memory limits cleanly to PerformanceConfig."""
    mem_mib = pdf_cfg.worker_memory_limit_mib
    max_pages = pdf_cfg.max_pages_per_request
    max_total_chars = pdf_cfg.max_total_characters
    if perf_cfg is not None:
        prof = perf_cfg.profile.lower()
        if prof == "ultra_lite":
            mem_mib = min(mem_mib, 192)
            max_pages = min(max_pages, 5)
            max_total_chars = min(max_total_chars, 12000)
        elif perf_cfg.memory_soft_limit_mb and perf_cfg.memory_soft_limit_mb < 512:
            mem_mib = min(mem_mib, 192)

    return EffectivePdfLimits(
        max_input_bytes=pdf_cfg.max_input_bytes,
        max_document_pages=pdf_cfg.max_document_pages,
        default_extract_pages=min(pdf_cfg.default_extract_pages, max_pages),
        max_pages_per_request=max_pages,
        max_characters_per_page=pdf_cfg.max_characters_per_page,
        max_total_characters=max_total_chars,
        max_search_matches=pdf_cfg.max_search_matches,
        max_snippet_characters=pdf_cfg.max_snippet_characters,
        worker_timeout_seconds=float(pdf_cfg.worker_timeout_seconds),
        max_worker_timeout_seconds=float(pdf_cfg.max_worker_timeout_seconds),
        worker_memory_limit_bytes=int(mem_mib) * _MIB,
        require_worker_resource_controls=bool(pdf_cfg.require_worker_resource_controls),
    )


def probe_job_object_support() -> dict[str, Any]:
    """Check whether Windows Job Object memory/process limits can be created & configured."""
    if platform.system() != "Windows":
        return {"supported": False, "reason": "Non-Windows platform"}
    job = WindowsJobObject(memory_limit_bytes=256 * _MIB)
    try:
        job.create_and_configure()
        return {"supported": True, "reason": "Windows Job Object memory, active-process, and kill-on-close limits verified."}
    except DocumentControlError as exc:
        return {"supported": False, "reason": exc.message}
    finally:
        job.close()


class WindowsJobObject:
    """Manages an anonymous Windows Job Object enforcing worker memory, single-process, & kill-on-close caps."""

    def __init__(self, *, memory_limit_bytes: int) -> None:
        self._limit_bytes = max(32 * _MIB, int(memory_limit_bytes))
        self._handle: int | None = None
        self._k32 = getattr(getattr(ctypes, "windll", None), "kernel32", None)

    @property
    def is_active(self) -> bool:
        return bool(self._handle)

    def create_and_configure(self) -> None:
        if platform.system() != "Windows" or self._k32 is None:
            raise DocumentControlError(
                "PDF_WORKER_RESOURCE_CONTROL_FAILED",
                "Windows Job Object controls are unavailable on this platform.",
            )
        k32 = self._k32
        k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        k32.SetInformationJobObject.restype = wintypes.BOOL

        hjob = k32.CreateJobObjectW(None, None)
        if not hjob:
            raise DocumentControlError(
                "PDF_WORKER_RESOURCE_CONTROL_FAILED",
                f"CreateJobObjectW failed (win32_error={ctypes.get_last_error()}).",
            )
        self._handle = int(hjob)

        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = (
            _JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            | _JOB_OBJECT_LIMIT_PROCESS_MEMORY
            | _JOB_OBJECT_LIMIT_JOB_MEMORY
            | _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        )
        info.BasicLimitInformation.ActiveProcessLimit = 1
        info.ProcessMemoryLimit = self._limit_bytes
        info.JobMemoryLimit = self._limit_bytes

        ok = bool(
            k32.SetInformationJobObject(
                wintypes.HANDLE(self._handle),
                _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
        )
        if not ok:
            err = ctypes.get_last_error()
            self.close()
            raise DocumentControlError(
                "PDF_WORKER_RESOURCE_CONTROL_FAILED",
                f"SetInformationJobObject failed (win32_error={err}).",
            )

    def assign_process_handle(self, process_handle: int) -> None:
        if not self._handle or self._k32 is None:
            raise DocumentControlError("PDF_WORKER_RESOURCE_CONTROL_FAILED", "Job Object is not initialized.")
        self._k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self._k32.AssignProcessToJobObject.restype = wintypes.BOOL
        ok = bool(
            self._k32.AssignProcessToJobObject(
                wintypes.HANDLE(self._handle),
                wintypes.HANDLE(process_handle),
            )
        )
        if not ok:
            raise DocumentControlError(
                "PDF_WORKER_RESOURCE_CONTROL_FAILED",
                f"AssignProcessToJobObject failed (win32_error={ctypes.get_last_error()}).",
            )

    def query_peak_memory_bytes(self) -> int | None:
        if not self._handle or self._k32 is None:
            return None
        try:
            self._k32.QueryInformationJobObject.argtypes = [
                wintypes.HANDLE,
                ctypes.c_int,
                wintypes.LPVOID,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
            ]
            self._k32.QueryInformationJobObject.restype = wintypes.BOOL
            info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            ret_len = wintypes.DWORD(0)
            ok = bool(
                self._k32.QueryInformationJobObject(
                    wintypes.HANDLE(self._handle),
                    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                    ctypes.byref(info),
                    ctypes.sizeof(info),
                    ctypes.byref(ret_len),
                )
            )
            if ok:
                return int(info.PeakProcessMemoryUsed or info.PeakJobMemoryUsed)
        except (AttributeError, OSError):
            pass
        return None

    def terminate(self, exit_code: int = 1) -> bool:
        if not self._handle or self._k32 is None:
            return False
        self._k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self._k32.TerminateJobObject.restype = wintypes.BOOL
        return bool(self._k32.TerminateJobObject(wintypes.HANDLE(self._handle), exit_code))

    def close(self) -> None:
        if self._handle and self._k32 is not None:
            try:
                self._k32.CloseHandle.argtypes = [wintypes.HANDLE]
                self._k32.CloseHandle.restype = wintypes.BOOL
                self._k32.CloseHandle(wintypes.HANDLE(self._handle))
            except (AttributeError, OSError):
                pass
            self._handle = None
