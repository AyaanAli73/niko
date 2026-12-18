"""Conservative BOM detection, strict Unicode decoding/encoding, and binary-content screening."""

from __future__ import annotations

import codecs
import re
from dataclasses import dataclass

from jarvis_lite.tools.file_control.editing.errors import TextControlError

# Reject ASCII NUL and C0 controls except TAB (\x09), LF (\x0a), CR (\x0d)
_DISALLOWED_TEXT_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class DecodedTextContent:
    text: str
    encoding: str  # "utf-8", "utf-8-sig", "utf-16-le", "utf-16-be"
    bom_present: bool


def validate_text_payload_unicode(text: str) -> None:
    """Ensure user-provided text is valid Unicode without NUL, lone surrogates, or unsafe control chars."""
    if not isinstance(text, str):
        raise TextControlError("TEXT_ENCODING_UNSUPPORTED", "Text payload must be a string.")
    if _DISALLOWED_TEXT_CTRL_RE.search(text):
        raise TextControlError(
            "TEXT_ENCODING_UNSUPPORTED",
            "Text payload contains disallowed binary NUL or control characters.",
        )
    try:
        text.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise TextControlError(
            "TEXT_ENCODING_UNSUPPORTED",
            f"Text payload contains invalid Unicode surrogate code points: {exc}",
        ) from exc


def detect_and_decode_bytes(
    raw_bytes: bytes,
    *,
    requested_encoding: str | None = None,
) -> DecodedTextContent:
    """Conservatively decode plain-text bytes strictly (UTF-8, UTF-8 BOM, UTF-16 LE/BE BOM)."""
    if not raw_bytes:
        enc = requested_encoding.lower() if requested_encoding else "utf-8"
        if enc not in {"utf-8", "utf-8-sig", "utf-16-le", "utf-16-be"}:
            raise TextControlError("TEXT_ENCODING_UNSUPPORTED", f"Unsupported encoding '{enc}'.")
        return DecodedTextContent(text="", encoding=enc, bom_present=False)

    # Check BOMs strictly before UTF-8 heuristics
    if raw_bytes.startswith(codecs.BOM_UTF8):
        body = raw_bytes[len(codecs.BOM_UTF8) :]
        if b"\x00" in body:
            raise TextControlError("TEXT_FILE_UNSUPPORTED", "Binary NUL bytes detected inside UTF-8 BOM file.")
        try:
            return DecodedTextContent(text=body.decode("utf-8", errors="strict"), encoding="utf-8-sig", bom_present=True)
        except UnicodeDecodeError as exc:
            raise TextControlError("TEXT_ENCODING_UNSUPPORTED", f"Invalid UTF-8 byte sequence: {exc}") from exc

    if raw_bytes.startswith(codecs.BOM_UTF16_LE):
        body = raw_bytes[len(codecs.BOM_UTF16_LE) :]
        if len(body) % 2 != 0:
            raise TextControlError("TEXT_ENCODING_UNSUPPORTED", "Truncated odd-byte UTF-16 LE sequence.")
        try:
            decoded = body.decode("utf-16-le", errors="strict")
        except UnicodeDecodeError as exc:
            raise TextControlError("TEXT_ENCODING_UNSUPPORTED", f"Invalid UTF-16 LE sequence: {exc}") from exc
        if _DISALLOWED_TEXT_CTRL_RE.search(decoded):
            raise TextControlError("TEXT_FILE_UNSUPPORTED", "Binary control bytes detected in UTF-16 LE file.")
        return DecodedTextContent(text=decoded, encoding="utf-16-le", bom_present=True)

    if raw_bytes.startswith(codecs.BOM_UTF16_BE):
        body = raw_bytes[len(codecs.BOM_UTF16_BE) :]
        if len(body) % 2 != 0:
            raise TextControlError("TEXT_ENCODING_UNSUPPORTED", "Truncated odd-byte UTF-16 BE sequence.")
        try:
            decoded = body.decode("utf-16-be", errors="strict")
        except UnicodeDecodeError as exc:
            raise TextControlError("TEXT_ENCODING_UNSUPPORTED", f"Invalid UTF-16 BE sequence: {exc}") from exc
        if _DISALLOWED_TEXT_CTRL_RE.search(decoded):
            raise TextControlError("TEXT_FILE_UNSUPPORTED", "Binary control bytes detected in UTF-16 BE file.")
        return DecodedTextContent(text=decoded, encoding="utf-16-be", bom_present=True)

    # Reject binary payloads containing NUL bytes unless an explicit UTF-16 encoding was requested safely
    if requested_encoding and requested_encoding.lower() in {"utf-16-le", "utf-16-be"}:
        enc = requested_encoding.lower()
        if len(raw_bytes) % 2 != 0:
            raise TextControlError("TEXT_ENCODING_UNSUPPORTED", f"Odd byte count incompatible with {enc}.")
        try:
            decoded = raw_bytes.decode(enc, errors="strict")
        except UnicodeDecodeError as exc:
            raise TextControlError("TEXT_ENCODING_UNSUPPORTED", f"Invalid {enc} bytes: {exc}") from exc
        return DecodedTextContent(text=decoded, encoding=enc, bom_present=False)

    if b"\x00" in raw_bytes:
        raise TextControlError(
            "TEXT_FILE_UNSUPPORTED",
            "Binary content (NUL bytes without UTF-16 BOM) detected; binary editing is prohibited.",
        )

    enc_choice = (requested_encoding or "utf-8").lower()
    if enc_choice not in {"utf-8", "utf-8-sig"}:
        raise TextControlError("TEXT_ENCODING_UNSUPPORTED", f"Unsupported encoding '{enc_choice}'.")

    try:
        decoded = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise TextControlError(
            "TEXT_ENCODING_UNSUPPORTED",
            f"File could not be strictly decoded as UTF-8: {exc}",
        ) from exc

    if _DISALLOWED_TEXT_CTRL_RE.search(decoded):
        raise TextControlError(
            "TEXT_FILE_UNSUPPORTED",
            "Unsupported binary control bytes detected inside file.",
        )
    return DecodedTextContent(text=decoded, encoding="utf-8", bom_present=False)


def encode_text_bytes(
    text: str,
    *,
    encoding: str = "utf-8",
    bom_present: bool = False,
) -> bytes:
    """Encode validated Unicode text deterministically preserving encoding & BOM semantics."""
    validate_text_payload_unicode(text)
    enc = encoding.lower()
    try:
        if enc == "utf-8-sig" or (enc == "utf-8" and bom_present):
            return codecs.BOM_UTF8 + text.encode("utf-8", errors="strict")
        if enc == "utf-8":
            return text.encode("utf-8", errors="strict")
        if enc == "utf-16-le":
            prefix = codecs.BOM_UTF16_LE if bom_present else b""
            return prefix + text.encode("utf-16-le", errors="strict")
        if enc == "utf-16-be":
            prefix = codecs.BOM_UTF16_BE if bom_present else b""
            return prefix + text.encode("utf-16-be", errors="strict")
    except UnicodeEncodeError as exc:
        raise TextControlError("TEXT_ENCODING_UNSUPPORTED", f"Failed to encode text as {encoding}: {exc}") from exc
    raise TextControlError("TEXT_ENCODING_UNSUPPORTED", f"Unsupported encoding '{encoding}'.")
