"""Read-only Windows file-association discovery and safety verification."""

from __future__ import annotations

import ctypes
import platform
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.tools.document_control.models import DocumentType

_ASSOCF_NONE = 0x00000000
_ASSOCSTR_EXECUTABLE = 2
_ASSOCSTR_FRIENDLYAPPNAME = 4

_FORBIDDEN_HANDLER_EXES = frozenset(
    {
        "cmd.exe",
        "powershell.exe",
        "pwsh.exe",
        "wscript.exe",
        "cscript.exe",
        "mshta.exe",
        "rundll32.exe",
        "regsvr32.exe",
        "python.exe",
        "pythonw.exe",
        "msiexec.exe",
    }
)

_APPROVED_PDF_HANDLER_EXES = frozenset(
    {
        "msedge.exe",
        "chrome.exe",
        "acrord32.exe",
        "acrobat.exe",
        "sumatrapdf.exe",
        "firefox.exe",
        "brave.exe",
    }
)
_APPROVED_PDF_PROGID_PREFIXES = (
    "msedgepdf",
    "chromepdf",
    "chromehtml",
    "msedgehtm",
    "acroexch.document",
    "acrobat.document",
    "sumatrapdf",
    "firefoxpdf",
    "bravehtml",
    "appx",  # Store Edge/Reader UWP ProgIDs checked alongside executable
)

_APPROVED_TEXT_HANDLER_EXES = frozenset(
    {
        "notepad.exe",
        "code.exe",
        "notepad++.exe",
    }
)
_APPROVED_TEXT_PROGID_PREFIXES = (
    "txtfile",
    "txtfilelegacy",
    "applications\\notepad.exe",
    "vscode",
    "appx",
)


@dataclass(frozen=True)
class RegisteredHandlerInfo:
    extension: str
    executable_path: str | None
    friendly_name: str | None
    prog_id: str | None
    discovery_source: str


def _assoc_query_string(ext: str, assoc_str: int) -> str | None:
    if platform.system() != "Windows":
        return None
    try:
        shlwapi = ctypes.windll.shlwapi
        shlwapi.AssocQueryStringW.argtypes = [
            wintypes.DWORD,
            ctypes.c_int,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        shlwapi.AssocQueryStringW.restype = ctypes.c_long
        cch = wintypes.DWORD(520)
        buf = ctypes.create_unicode_buffer(520)
        hr = shlwapi.AssocQueryStringW(_ASSOCF_NONE, assoc_str, ext, None, buf, ctypes.byref(cch))
        if hr == 0 and buf.value:
            return str(buf.value).strip()
        return None
    except (AttributeError, OSError):
        return None


def _read_registry_prog_id(ext: str) -> str | None:
    if platform.system() != "Windows":
        return None
    try:
        import winreg

        for subkey, val_name in (
            (rf"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{ext}\UserChoice", "ProgId"),
            (ext, ""),
        ):
            hive = winreg.HKEY_CURRENT_USER if "Explorer" in subkey else winreg.HKEY_CLASSES_ROOT
            try:
                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as k:
                    val, _ = winreg.QueryValueEx(k, val_name)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
            except OSError:
                continue
        return None
    except ImportError:
        return None


def probe_windows_registered_handler(extension: str) -> RegisteredHandlerInfo:
    """Read-only Windows file-association inspection (never invokes shell command strings)."""
    ext = extension if extension.startswith(".") else f".{extension}"
    ext = ext.lower()
    exe_path = _assoc_query_string(ext, _ASSOCSTR_EXECUTABLE)
    friendly = _assoc_query_string(ext, _ASSOCSTR_FRIENDLYAPPNAME)
    prog_id = _read_registry_prog_id(ext)
    return RegisteredHandlerInfo(
        extension=ext,
        executable_path=exe_path,
        friendly_name=friendly,
        prog_id=prog_id,
        discovery_source="shlwapi_assocquery" if (exe_path or friendly) else ("winreg_progid" if prog_id else "none"),
    )


def verify_registered_handler_policy(
    *,
    doc_type: DocumentType,
    handler: RegisteredHandlerInfo,
    probe_fn: Callable[[str], RegisteredHandlerInfo] | None = None,
) -> tuple[bool, str]:
    """Validate whether discovered Windows handler is approved and non-script/non-shell."""
    _ = probe_fn
    exe_name = Path(handler.executable_path).name.lower() if handler.executable_path else ""
    prog_low = (handler.prog_id or "").lower()

    if exe_name and exe_name in _FORBIDDEN_HANDLER_EXES:
        return False, f"Registered handler '{exe_name}' is a forbidden shell/script interpreter."

    if doc_type == DocumentType.SOURCE_CODE:
        return False, "Source-code files must use an explicit approved editor, never general OS associations."

    if doc_type == DocumentType.PDF:
        if exe_name in _APPROVED_PDF_HANDLER_EXES:
            if handler.executable_path and not Path(handler.executable_path).is_file():
                return False, f"Registered handler path '{handler.executable_path}' does not exist."
            return True, f"Verified registered PDF handler '{exe_name}'."
        # Modern Windows Store / AppX UWP ProgIDs (e.g. AppXd4nrz8ff68srnhf9t5a8sbjyar1cr723 for Edge PDF)
        if not exe_name and any(prog_low.startswith(p) for p in _APPROVED_PDF_PROGID_PREFIXES):
            friendly_low = (handler.friendly_name or "").lower()
            if "edge" in friendly_low or "chrome" in friendly_low or "acrobat" in friendly_low or "sumatra" in friendly_low or "mse" in prog_low:
                return True, f"Verified packaged PDF association ({handler.friendly_name or handler.prog_id})."
        return False, (
            f"Unverified or unrecognized PDF file association (exe='{exe_name or 'none'}', prog_id='{handler.prog_id or 'none'}')."
        )

    if doc_type in {DocumentType.PLAIN_TEXT, DocumentType.MARKDOWN}:
        if exe_name in _APPROVED_TEXT_HANDLER_EXES:
            if handler.executable_path and not Path(handler.executable_path).is_file():
                return False, f"Registered handler path '{handler.executable_path}' does not exist."
            return True, f"Verified registered text handler '{exe_name}'."
        if any(prog_low.startswith(p) for p in _APPROVED_TEXT_PROGID_PREFIXES):
            friendly_low = (handler.friendly_name or "").lower()
            if "notepad" in friendly_low or "code" in friendly_low or prog_low in {"txtfile", "txtfilelegacy"}:
                return True, f"Verified text editor association ({handler.friendly_name or handler.prog_id})."
        return False, (
            f"Unverified or unrecognized text association (exe='{exe_name or 'none'}', prog_id='{handler.prog_id or 'none'}')."
        )

    return False, f"Document type '{doc_type.value}' is not eligible for association opening."
