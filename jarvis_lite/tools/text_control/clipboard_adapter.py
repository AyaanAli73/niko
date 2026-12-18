"""Win32 clipboard observation and CF_UNICODETEXT preservation adapter."""

from __future__ import annotations

import ctypes
import platform
from ctypes import wintypes

from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.text_control.models import ClipboardSnapshot

CF_TEXT = 1
CF_OEMTEXT = 7
CF_UNICODETEXT = 13
CF_LOCALE = 16
GMEM_MOVEABLE = 0x0002

_PRESERVABLE_TEXT_FORMATS = frozenset({CF_TEXT, CF_OEMTEXT, CF_UNICODETEXT, CF_LOCALE})


class Win32ClipboardAdapter:
    """Safe, bounded Windows clipboard adapter supporting CF_UNICODETEXT snapshots only."""

    def __init__(self) -> None:
        self._initialized = False
        self._u32 = None
        self._k32 = None

    def _ensure_init(self) -> bool:
        if platform.system() != "Windows":
            return False
        if self._initialized:
            return self._u32 is not None and self._k32 is not None
        self._initialized = True
        try:
            u32 = ctypes.windll.user32
            k32 = ctypes.windll.kernel32
            u32.GetClipboardSequenceNumber.argtypes = []
            u32.GetClipboardSequenceNumber.restype = wintypes.DWORD
            u32.OpenClipboard.argtypes = [wintypes.HWND]
            u32.OpenClipboard.restype = wintypes.BOOL
            u32.CloseClipboard.argtypes = []
            u32.CloseClipboard.restype = wintypes.BOOL
            u32.EnumClipboardFormats.argtypes = [wintypes.UINT]
            u32.EnumClipboardFormats.restype = wintypes.UINT
            u32.GetClipboardData.argtypes = [wintypes.UINT]
            u32.GetClipboardData.restype = wintypes.HANDLE
            u32.EmptyClipboard.argtypes = []
            u32.EmptyClipboard.restype = wintypes.BOOL
            u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
            u32.SetClipboardData.restype = wintypes.HANDLE

            k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
            k32.GlobalAlloc.restype = wintypes.HGLOBAL
            k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
            k32.GlobalLock.restype = ctypes.c_void_p
            k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
            k32.GlobalUnlock.restype = wintypes.BOOL
            k32.GlobalFree.argtypes = [wintypes.HGLOBAL]
            k32.GlobalFree.restype = wintypes.HGLOBAL

            self._u32 = u32
            self._k32 = k32
            return True
        except (AttributeError, OSError):
            return False

    def is_available(self) -> bool:
        return self._ensure_init()

    def get_sequence_number(self) -> int:
        if not self._ensure_init():
            return 0
        return int(self._u32.GetClipboardSequenceNumber())

    def inspect_snapshot(self) -> ClipboardSnapshot:
        """Read sequence number, enumerate present formats, and capture CF_UNICODETEXT if exclusively text."""
        if not self._ensure_init():
            raise TextControlError("CLIPBOARD_PRESERVATION_UNSUPPORTED", "Win32 clipboard APIs unavailable.")
        seq = int(self._u32.GetClipboardSequenceNumber())
        if not self._u32.OpenClipboard(None):
            raise TextControlError("CLIPBOARD_BUSY", "Clipboard is currently locked by another application.")
        try:
            formats: list[int] = []
            fmt = self._u32.EnumClipboardFormats(0)
            while fmt:
                formats.append(int(fmt))
                fmt = self._u32.EnumClipboardFormats(fmt)

            if not formats:
                return ClipboardSnapshot(sequence_number=seq, present_formats=(), preservable=True, text_content=None)

            if not set(formats).issubset(_PRESERVABLE_TEXT_FORMATS):
                return ClipboardSnapshot(
                    sequence_number=seq,
                    present_formats=tuple(formats),
                    preservable=False,
                    text_content=None,
                    unsupported_reason="Clipboard contains non-text or rich formats (e.g. image/file-drop/RTF/HTML) that plain-text backup cannot preserve.",
                )

            text_val: str | None = None
            if CF_UNICODETEXT in formats:
                handle = self._u32.GetClipboardData(CF_UNICODETEXT)
                if handle:
                    ptr = self._k32.GlobalLock(handle)
                    if ptr:
                        try:
                            text_val = ctypes.wstring_at(ptr)
                        finally:
                            self._k32.GlobalUnlock(handle)

            return ClipboardSnapshot(
                sequence_number=seq,
                present_formats=tuple(formats),
                preservable=True,
                text_content=text_val,
            )
        finally:
            self._u32.CloseClipboard()

    def set_unicode_text(self, text: str) -> int:
        """Replace clipboard with Unicode text and return updated sequence number."""
        if not self._ensure_init():
            raise TextControlError("CLIPBOARD_PRESERVATION_UNSUPPORTED", "Win32 clipboard APIs unavailable.")
        encoded = (text + "\x00").encode("utf-16-le")
        h_mem = self._k32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not h_mem:
            raise TextControlError("CLIPBOARD_BUSY", "Failed allocating global memory for clipboard.")

        ptr = self._k32.GlobalLock(h_mem)
        if not ptr:
            self._k32.GlobalFree(h_mem)
            raise TextControlError("CLIPBOARD_BUSY", "Failed locking global memory for clipboard.")
        try:
            ctypes.memmove(ptr, encoded, len(encoded))
        finally:
            self._k32.GlobalUnlock(h_mem)

        if not self._u32.OpenClipboard(None):
            self._k32.GlobalFree(h_mem)
            raise TextControlError("CLIPBOARD_BUSY", "Clipboard is locked by another process.")
        try:
            self._u32.EmptyClipboard()
            if not self._u32.SetClipboardData(CF_UNICODETEXT, h_mem):
                self._k32.GlobalFree(h_mem)
                raise TextControlError("CLIPBOARD_BUSY", "SetClipboardData failed.")
        finally:
            self._u32.CloseClipboard()

        return int(self._u32.GetClipboardSequenceNumber())

    def clear_clipboard(self) -> int:
        if not self._ensure_init():
            raise TextControlError("CLIPBOARD_PRESERVATION_UNSUPPORTED", "Win32 clipboard APIs unavailable.")
        if not self._u32.OpenClipboard(None):
            raise TextControlError("CLIPBOARD_BUSY", "Clipboard locked during clear.")
        try:
            self._u32.EmptyClipboard()
        finally:
            self._u32.CloseClipboard()
        return int(self._u32.GetClipboardSequenceNumber())


win32_clipboard_adapter = Win32ClipboardAdapter()
