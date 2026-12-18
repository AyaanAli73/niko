"""Lazy optional pypdf dependency detection (never imported at JARVIS startup)."""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
from typing import Any

from jarvis_lite.tools.document_control.errors import DocumentControlError


def inspect_pdf_dependency() -> dict[str, Any]:
    """Inspect whether optional pypdf is importable without crashing if absent."""
    spec = None
    try:
        spec = importlib.util.find_spec("pypdf")
    except (ValueError, ImportError):
        spec = None

    if spec is None:
        return {
            "provider": "pypdf",
            "available": False,
            "version": None,
            "requires_python": ">=3.10",
            "requirements_file": "requirements/documents.txt",
            "message": "Optional PDF extraction dependency 'pypdf' is not installed.",
        }

    version: str | None = None
    try:
        version = importlib.metadata.version("pypdf")
    except importlib.metadata.PackageNotFoundError:
        try:
            mod = importlib.import_module("pypdf")
            version = str(getattr(mod, "__version__", "unknown"))
        except Exception:  # noqa: BLE001
            version = "unknown"

    return {
        "provider": "pypdf",
        "available": True,
        "version": version,
        "requires_python": ">=3.10",
        "requirements_file": "requirements/documents.txt",
        "message": f"pypdf {version} is available for offline local PDF parsing.",
    }


def load_pypdf_module() -> Any:
    """Lazily import pypdf only inside approved PDF worker or explicit test hooks."""
    try:
        return importlib.import_module("pypdf")
    except ImportError as exc:
        raise DocumentControlError(
            "PDF_DEPENDENCY_UNAVAILABLE",
            "Local PDF extraction package 'pypdf' is not installed. Document opening remains available.",
            remediation="Authorize and install optional requirements/documents.txt ('pypdf==7.3.1').",
        ) from exc
