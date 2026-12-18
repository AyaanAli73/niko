"""Document type classification and dangerous/executable extension blocking."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.schema import DocumentsConfig
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import DocumentType

DANGEROUS_BLOCKED_EXTENSIONS = frozenset(
    {
        ".exe",
        ".msi",
        ".bat",
        ".cmd",
        ".ps1",
        ".psm1",
        ".vbs",
        ".vbe",
        ".js_exec",
        ".jse",
        ".wsf",
        ".wsh",
        ".lnk",
        ".url",
        ".reg",
        ".scr",
        ".com",
        ".pif",
        ".dll",
        ".cpl",
        ".msc",
        ".hta",
        ".docm",
        ".dotm",
        ".xlsm",
        ".xltm",
        ".xlam",
        ".pptm",
        ".potm",
        ".ppam",
    }
)

_SENSITIVE_DOCUMENT_NAMES = frozenset(
    {
        ".env",
        ".env.local",
        ".env.production",
        ".npmrc",
        ".pypirc",
        ".netrc",
        "id_rsa",
        "id_ed25519",
        "credentials.json",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
        "secrets.txt",
        "tokens.json",
        "cookies.txt",
        "logins.json",
        "key4.db",
        "ntuser.dat",
    }
)
_SENSITIVE_DOCUMENT_EXTENSIONS = frozenset({".pem", ".key", ".p12", ".pfx", ".kdbx", ".jks", ".crt"})

_SOURCE_CODE_EXTENSIONS = frozenset({".py", ".js", ".html", ".css", ".json"})


def classify_document_extension(
    filename: str,
    *,
    docs_config: DocumentsConfig,
    for_opening: bool = False,
) -> tuple[DocumentType, str]:
    """Classify document type safely or reject dangerous/unsupported extensions."""
    low = Path(filename).name.strip().lower()
    if low in _SENSITIVE_DOCUMENT_NAMES or any(low.endswith(ext) for ext in _SENSITIVE_DOCUMENT_EXTENSIONS):
        raise DocumentControlError(
            "PROTECTED_PATH",
            f"File '{Path(filename).name}' matches a protected credential or key store.",
        )
    if "." not in low:
        raise DocumentControlError(
            "DOCUMENT_TYPE_UNSUPPORTED",
            "Extensionless files are not supported by Part 4.4 document operations.",
        )

    ext = "." + low.rsplit(".", 1)[1]
    if ext in DANGEROUS_BLOCKED_EXTENSIONS:
        raise DocumentControlError(
            "DOCUMENT_TYPE_UNSUPPORTED",
            f"Active or executable format '{ext}' is strictly blocked by document security policy.",
        )
    if ext == ".pdf":
        if for_opening and not docs_config.allow_pdf_opening:
            raise DocumentControlError("DOCUMENT_TYPE_UNSUPPORTED", "Opening PDF documents is disabled by configuration.")
        return DocumentType.PDF, ext
    if ext == ".txt":
        if for_opening and not docs_config.allow_text_opening:
            raise DocumentControlError("DOCUMENT_TYPE_UNSUPPORTED", "Opening plain-text documents is disabled by configuration.")
        return DocumentType.PLAIN_TEXT, ext
    if ext == ".md":
        if for_opening and not docs_config.allow_text_opening:
            raise DocumentControlError("DOCUMENT_TYPE_UNSUPPORTED", "Opening markdown documents is disabled by configuration.")
        return DocumentType.MARKDOWN, ext
    if ext in _SOURCE_CODE_EXTENSIONS:
        if for_opening and not docs_config.allow_source_editor_opening:
            raise DocumentControlError(
                "DOCUMENT_TYPE_UNSUPPORTED",
                f"Opening source-code document '{ext}' requires '[documents].allow_source_editor_opening = true' (approved editor only).",
            )
        return DocumentType.SOURCE_CODE, ext

    raise DocumentControlError(
        "DOCUMENT_TYPE_UNSUPPORTED",
        f"Extension '{ext}' is not supported by Part 4.4 document operations.",
    )
