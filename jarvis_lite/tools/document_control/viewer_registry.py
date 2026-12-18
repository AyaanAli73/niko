"""Approved viewer resolution integrating Part 2.1 ApplicationRegistry and read-only association checks."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import DocumentsConfig
from jarvis_lite.tools.application_registry.models import DiscoveryAvailability
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver
from jarvis_lite.tools.document_control.associations import (
    RegisteredHandlerInfo,
    probe_windows_registered_handler,
    verify_registered_handler_policy,
)
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import DocumentType, ViewerResolution

_APPROVED_PDF_APP_IDS = ("microsoft_edge", "google_chrome", "mozilla_firefox", "brave")
_APPROVED_EDITOR_APP_IDS = ("notepad", "vscode")

_OPTIONAL_PDF_VIEWER_CANDIDATES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "acrobat_reader",
        "Adobe Acrobat Reader",
        (
            r"%ProgramFiles%\Adobe\Acrobat DC\Acrobat\Acrobat.exe",
            r"%ProgramFiles(x86)%\Adobe\Acrobat Reader DC\Reader\AcroRd32.exe",
            r"%ProgramFiles%\Adobe\Acrobat Reader DC\Reader\AcroRd32.exe",
        ),
    ),
    (
        "sumatra_pdf",
        "SumatraPDF",
        (
            r"%LocalAppData%\SumatraPDF\SumatraPDF.exe",
            r"%ProgramFiles%\SumatraPDF\SumatraPDF.exe",
            r"%ProgramFiles(x86)%\SumatraPDF\SumatraPDF.exe",
        ),
    ),
)

_VIEWER_ALIASES = {
    "acrobat": "acrobat_reader",
    "adobe": "acrobat_reader",
    "adobe acrobat": "acrobat_reader",
    "adobe reader": "acrobat_reader",
    "sumatra": "sumatra_pdf",
    "sumatrapdf": "sumatra_pdf",
    "sumatra pdf": "sumatra_pdf",
}


class DocumentViewerRegistry:
    """Resolves explicit approved viewers and safe registered associations without modifying user defaults."""

    def __init__(
        self,
        *,
        app_registry: ApplicationRegistry | None = None,
        assoc_probe_fn: Callable[[str], RegisteredHandlerInfo] | None = None,
    ) -> None:
        self._apps = app_registry or ApplicationRegistry()
        self._app_resolver = ApplicationResolver(self._apps)
        self._assoc_probe = assoc_probe_fn or probe_windows_registered_handler

    @property
    def app_registry(self) -> ApplicationRegistry:
        return self._apps

    def list_available_viewers(self) -> dict[str, Any]:
        """Inspect installed approved PDF & text viewers (read-only)."""
        pdf_viewers: list[dict[str, Any]] = []
        text_viewers: list[dict[str, Any]] = []

        for aid in _APPROVED_PDF_APP_IDS:
            defn = self._apps.get(aid)
            disc = self._apps.discover_one(aid)
            if defn and disc and disc.availability == DiscoveryAvailability.AVAILABLE and disc.executable_path:
                pdf_viewers.append(
                    {
                        "app_id": aid,
                        "display_name": defn.display_name,
                        "executable_path": disc.executable_path,
                        "source": disc.discovery_source,
                    }
                )

        for vid, dname, cands in _OPTIONAL_PDF_VIEWER_CANDIDATES:
            for raw in cands:
                exp = Path(os.path.expandvars(raw))
                if exp.is_file():
                    pdf_viewers.append(
                        {
                            "app_id": vid,
                            "display_name": dname,
                            "executable_path": str(exp),
                            "source": "standard_path",
                        }
                    )
                    break

        for aid in _APPROVED_EDITOR_APP_IDS:
            defn = self._apps.get(aid)
            disc = self._apps.discover_one(aid)
            if defn and disc and disc.availability == DiscoveryAvailability.AVAILABLE and disc.executable_path:
                text_viewers.append(
                    {
                        "app_id": aid,
                        "display_name": defn.display_name,
                        "executable_path": disc.executable_path,
                        "source": disc.discovery_source,
                    }
                )

        pdf_assoc = self._assoc_probe(".pdf")
        txt_assoc = self._assoc_probe(".txt")
        return {
            "pdf_viewers": pdf_viewers,
            "text_editors": text_viewers,
            "registered_associations": {
                ".pdf": {
                    "executable": Path(pdf_assoc.executable_path).name if pdf_assoc.executable_path else None,
                    "friendly_name": pdf_assoc.friendly_name,
                    "prog_id": pdf_assoc.prog_id,
                    "verified": verify_registered_handler_policy(doc_type=DocumentType.PDF, handler=pdf_assoc)[0],
                },
                ".txt": {
                    "executable": Path(txt_assoc.executable_path).name if txt_assoc.executable_path else None,
                    "friendly_name": txt_assoc.friendly_name,
                    "prog_id": txt_assoc.prog_id,
                    "verified": verify_registered_handler_policy(doc_type=DocumentType.PLAIN_TEXT, handler=txt_assoc)[0],
                },
            },
        }

    def resolve_viewer(
        self,
        *,
        doc_type: DocumentType,
        extension: str,
        requested_viewer: str | None,
        docs_config: DocumentsConfig,
    ) -> ViewerResolution:
        """Resolve either explicit approved viewer or validated registered OS association."""
        if doc_type == DocumentType.SOURCE_CODE:
            # Source code can NEVER use OS shell associations; approved editors only!
            req = requested_viewer or "notepad"
            return self._resolve_explicit_viewer(req, doc_type=doc_type, docs_config=docs_config)

        if requested_viewer:
            if not docs_config.allow_explicit_viewer:
                raise DocumentControlError(
                    "VIEWER_NOT_AVAILABLE",
                    "Explicit viewer selection is disabled ('[documents].allow_explicit_viewer = false').",
                )
            return self._resolve_explicit_viewer(requested_viewer, doc_type=doc_type, docs_config=docs_config)

        if not docs_config.allow_registered_viewer:
            raise DocumentControlError(
                "VIEWER_NOT_AVAILABLE",
                "Registered default viewer opening is disabled ('[documents].allow_registered_viewer = false').",
            )

        handler = self._assoc_probe(extension)
        ok, reason = verify_registered_handler_policy(doc_type=doc_type, handler=handler)
        if docs_config.require_verified_handler and not ok:
            raise DocumentControlError(
                "DOCUMENT_ASSOCIATION_UNVERIFIED",
                reason,
                remediation="Specify an explicitly approved viewer (e.g. 'Open this PDF in Chrome' or 'Notes.txt Notepad mein kholo').",
            )

        exe_p = Path(handler.executable_path) if handler.executable_path else None
        return ViewerResolution(
            approved=True,
            mode="registered_association",
            app_id=exe_p.stem.lower() if exe_p else (handler.prog_id or "registered_handler"),
            display_name=handler.friendly_name or (exe_p.name if exe_p else "Registered Viewer"),
            executable_path=exe_p,
            prog_id=handler.prog_id,
            verification_status=reason,
            requires_shellexecute=True,
        )

    def _resolve_explicit_viewer(
        self,
        viewer_name: str,
        *,
        doc_type: DocumentType,
        docs_config: DocumentsConfig,
    ) -> ViewerResolution:
        key = " ".join(viewer_name.strip().lower().split())
        mapped = _VIEWER_ALIASES.get(key)

        if mapped in {"acrobat_reader", "sumatra_pdf"}:
            if doc_type != DocumentType.PDF:
                raise DocumentControlError(
                    "VIEWER_NOT_AVAILABLE",
                    f"Viewer '{viewer_name}' only opens PDF documents cleanly.",
                )
            for vid, dname, cands in _OPTIONAL_PDF_VIEWER_CANDIDATES:
                if vid == mapped:
                    for raw in cands:
                        exp = Path(os.path.expandvars(raw))
                        if exp.is_file():
                            return ViewerResolution(
                                approved=True,
                                mode="explicit_viewer",
                                app_id=vid,
                                display_name=dname,
                                executable_path=exp,
                                prog_id=None,
                                verification_status="Approved installed PDF viewer.",
                                requires_shellexecute=False,
                            )
            raise DocumentControlError("VIEWER_NOT_AVAILABLE", f"'{viewer_name}' is not installed on this machine.")

        res = self._app_resolver.resolve(viewer_name)
        if not res.found or res.definition is None or res.discovery is None:
            raise DocumentControlError(
                "VIEWER_NOT_AVAILABLE",
                f"Viewer '{viewer_name}' is not in the approved JARVIS application registry.",
            )

        aid = res.definition.app_id
        allowed_ids = _APPROVED_PDF_APP_IDS if doc_type == DocumentType.PDF else _APPROVED_EDITOR_APP_IDS
        if doc_type in {DocumentType.PLAIN_TEXT, DocumentType.MARKDOWN}:
            allowed_ids = _APPROVED_EDITOR_APP_IDS + ("microsoft_edge", "google_chrome")
        if doc_type == DocumentType.SOURCE_CODE:
            allowed_ids = _APPROVED_EDITOR_APP_IDS

        if aid not in allowed_ids:
            raise DocumentControlError(
                "VIEWER_NOT_AVAILABLE",
                f"Application '{res.definition.display_name}' is not an approved viewer for {doc_type.value}.",
            )
        if res.discovery.availability != DiscoveryAvailability.AVAILABLE or not res.discovery.executable_path:
            raise DocumentControlError(
                "VIEWER_NOT_AVAILABLE",
                f"Approved viewer '{res.definition.display_name}' is not currently installed or available.",
            )

        exe = Path(res.discovery.executable_path)
        if not exe.is_file():
            raise DocumentControlError("VIEWER_NOT_AVAILABLE", f"Viewer executable '{exe.name}' not found.")

        return ViewerResolution(
            approved=True,
            mode="explicit_viewer",
            app_id=aid,
            display_name=res.definition.display_name,
            executable_path=exe,
            prog_id=None,
            verification_status=f"Approved {res.definition.display_name} executable resolved.",
            requires_shellexecute=False,
        )
