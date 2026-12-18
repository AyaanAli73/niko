"""Single-mechanism approved document target resolution and staleness checking."""

from __future__ import annotations

import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import DocumentsConfig, FilesConfig
from jarvis_lite.tools.document_control.document_context import DocumentContextStore
from jarvis_lite.tools.document_control.document_types import classify_document_extension
from jarvis_lite.tools.document_control.eligibility import (
    EligibleDocumentFile,
    authorize_document_operation,
    validate_document_file,
)
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.document_control.models import DocumentTarget, SelectionSource
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.path_validator import is_within_root
from jarvis_lite.tools.file_control.root_registry import ApprovedRootRegistry
from jarvis_lite.tools.file_control.search_service import FileSearchService
from jarvis_lite.tools.file_control.verification import verify_live_target


class DocumentTargetResolver:
    """Resolves exactly one approved source selection mechanism into a validated DocumentTarget."""

    def __init__(
        self,
        *,
        files_config: FilesConfig,
        docs_config: DocumentsConfig,
        root_registry: ApprovedRootRegistry,
        search_service: FileSearchService,
        context_store: DocumentContextStore,
        project_root: Path | None = None,
    ) -> None:
        self._files_cfg = files_config
        self._docs_cfg = docs_config
        self._roots = root_registry
        self._search = search_service
        self._ctx_store = context_store
        self._project_root = project_root
        self._lock = threading.Lock()
        self._id_cache: dict[str, DocumentTarget] = {}

    def remember_target(self, target: DocumentTarget) -> None:
        with self._lock:
            self._prune_id_cache_locked()
            self._id_cache[target.document_id] = target
            if len(self._id_cache) > 50:
                oldest = next(iter(self._id_cache))
                self._id_cache.pop(oldest, None)

    def clear_cache(self) -> None:
        with self._lock:
            self._id_cache.clear()

    def _prune_id_cache_locked(self) -> None:
        now_m = time.monotonic()
        self._id_cache = {
            k: v
            for k, v in self._id_cache.items()
            if v.expires_at_monotonic > now_m and v.session_id == self._ctx_store.session_id
        }

    def resolve(
        self,
        *,
        operation: str,
        root: str | None = None,
        relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        file_id: str | None = None,
        document: str | None = None,
    ) -> DocumentTarget:
        """Resolve a single source mechanism (path OR snapshot index OR file_id OR 'current')."""
        has_path = bool(relative_path and str(relative_path).strip())
        has_index = index is not None
        has_file_id = bool(file_id and str(file_id).strip())
        has_current = bool(document and str(document).strip().lower() == "current")

        if document and not has_current and not has_path and not has_index and not has_file_id:
            # Allow `document="notes.txt"` shorthand as explicit relative path when root/ambiguous check applies
            relative_path = str(document).strip()
            has_path = True

        mechanisms = sum(1 for flag in (has_path, has_index, has_file_id, has_current) if flag)
        if mechanisms == 0:
            # Fallback to valid current context if user asked e.g. "open it" / "page count" without naming
            cur = self._ctx_store.get_valid()
            if cur is None:
                raise DocumentControlError(
                    "DOCUMENT_CONTEXT_NOT_FOUND",
                    "Specify a document path, search result index, or select an approved document first.",
                )
            has_current = True
        elif mechanisms > 1:
            raise DocumentControlError(
                "DOCUMENT_AMBIGUOUS",
                "Provide exactly one document selector per request (relative_path OR index OR file_id OR document='current').",
            )

        sel_source: SelectionSource
        resolved_root: str
        resolved_rel: str
        pre_doc_id: str | None = None

        if has_current:
            cur = self._ctx_store.get_valid()
            if cur is None:
                raise DocumentControlError(
                    "DOCUMENT_CONTEXT_NOT_FOUND",
                    "No valid active document context in current session (it may have expired or changed on disk).",
                )
            sel_source = SelectionSource.CURRENT_DOCUMENT_CONTEXT
            resolved_root = cur.root_id
            resolved_rel = cur.relative_path
            pre_doc_id = cur.selected_document_id

        elif has_index:
            assert index is not None
            try:
                _, cached = self._search.snapshot_store.resolve_index(index, snapshot_id=snapshot_id)
                approved_list = [r for r in self._roots.list_roots() if r.is_searchable]
                verify_live_target(
                    target_path=Path(cached.full_path),
                    approved_roots=approved_list,
                    config=self._files_cfg,
                    project_root=self._project_root,
                    snapshot_match=cached,
                )
            except FileControlError as exc:
                if exc.error_code in {"FILE_REFERENCE_STALE", "SEARCH_SNAPSHOT_EXPIRED"}:
                    raise DocumentControlError("DOCUMENT_REFERENCE_STALE", exc.message, remediation=exc.remediation) from exc
                if exc.error_code in {"PATH_OUTSIDE_APPROVED_ROOTS", "PROTECTED_PATH_BLOCKED"}:
                    raise DocumentControlError("PROTECTED_PATH", exc.message) from exc
                if exc.error_code == "REPARSE_POINT_SKIPPED":
                    raise DocumentControlError("REPARSE_POINT_REJECTED", exc.message) from exc
                raise DocumentControlError("DOCUMENT_NOT_FOUND", exc.message) from exc
            sel_source = SelectionSource.FILE_SEARCH_RESULT
            resolved_root = cached.root_id
            resolved_rel = cached.relative_path

        elif has_file_id:
            fid = str(file_id).strip()
            with self._lock:
                self._prune_id_cache_locked()
                prev = self._id_cache.get(fid)
            if prev is None:
                cur = self._ctx_store.get_valid()
                if cur is not None and cur.selected_document_id == fid:
                    resolved_root = cur.root_id
                    resolved_rel = cur.relative_path
                    pre_doc_id = fid
                else:
                    raise DocumentControlError(
                        "DOCUMENT_REFERENCE_STALE",
                        f"Temporary document ID '{fid}' is expired or unknown in this session.",
                    )
            else:
                resolved_root = prev.root_id
                resolved_rel = prev.relative_path
                pre_doc_id = fid
            sel_source = SelectionSource.TEMPORARY_FILE_ID

        else:
            assert relative_path is not None
            raw_rel = relative_path.strip()
            sel_source = SelectionSource.EXPLICIT_APPROVED_PATH
            if root:
                r_obj, _ = authorize_document_operation(
                    root_registry=self._roots,
                    files_config=self._files_cfg,
                    docs_config=self._docs_cfg,
                    root_name=root,
                    operation=operation,
                )
                resolved_root = r_obj.root_id
                resolved_rel = self._resolve_within_root_by_path_or_name(r_obj, raw_rel, operation=operation)
            else:
                resolved_root, resolved_rel = self._resolve_unscoped_name(raw_rel)

        # Final authorization + strict disk/eligibility validation
        auth_root, auth_rcfg = authorize_document_operation(
            root_registry=self._roots,
            files_config=self._files_cfg,
            docs_config=self._docs_cfg,
            root_name=resolved_root,
            operation=operation,
        )
        elig = validate_document_file(
            root=auth_root,
            root_config=auth_rcfg,
            relative_path=resolved_rel,
            operation=operation,
            files_config=self._files_cfg,
            docs_config=self._docs_cfg,
            project_root=self._project_root,
        )
        return self._build_target(elig, sel_source=sel_source, existing_doc_id=pre_doc_id)

    def _resolve_within_root_by_path_or_name(self, r_obj: Any, raw_rel: str, *, operation: str) -> str:
        assert r_obj.resolved_path is not None
        direct = r_obj.resolved_path / raw_rel
        if is_within_root(direct, r_obj.resolved_path) and os.path.lexists(direct) and os.path.isfile(direct):
            return raw_rel
        if "/" in raw_rel or "\\" in raw_rel:
            return raw_rel
        # Check bounded filename match inside approved root only (strictly no full-disk search!)
        matches = self._scan_exact_filename(r_obj.resolved_path, raw_rel)
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise DocumentControlError(
                "DOCUMENT_AMBIGUOUS",
                f"Multiple documents named '{raw_rel}' found in '{r_obj.root_id}'; specify a relative path.",
                details={"candidates": matches[:5]},
            )
        # Let validate_document_file report exact extension / missing-file error cleanly
        classify_document_extension(raw_rel, docs_config=self._docs_cfg, for_opening=(operation == "open"))
        return raw_rel

    def _resolve_unscoped_name(self, raw_rel: str) -> tuple[str, str]:
        approved_list = [r for r in self._roots.list_roots() if r.is_searchable]
        if not approved_list:
            raise DocumentControlError(
                "DOCUMENT_ACCESS_DENIED",
                "No approved document roots are currently enabled.",
            )
        hits: list[tuple[str, str]] = []
        for ar in approved_list:
            assert ar.resolved_path is not None
            cand = ar.resolved_path / raw_rel
            if is_within_root(cand, ar.resolved_path) and os.path.lexists(cand) and os.path.isfile(cand):
                hits.append((ar.root_id, raw_rel))
            elif "/" not in raw_rel and "\\" not in raw_rel:
                for rel_hit in self._scan_exact_filename(ar.resolved_path, raw_rel):
                    hits.append((ar.root_id, rel_hit))

        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise DocumentControlError(
                "DOCUMENT_AMBIGUOUS",
                f"Multiple approved documents match '{raw_rel}'; please specify the approved root or relative path.",
                details={"candidates": [f"{r}:{p}" for r, p in hits[:5]]},
            )
        # Validate extension first if filename given
        classify_document_extension(raw_rel, docs_config=self._docs_cfg, for_opening=False)
        raise DocumentControlError("DOCUMENT_NOT_FOUND", f"Document '{raw_rel}' was not found inside approved roots.")

    def _scan_exact_filename(self, root_path: Path, filename: str) -> list[str]:
        """Bounded shallow check across approved root (max depth 3, max 500 entries, never following links)."""
        target_cf = filename.casefold()
        found: list[str] = []
        stack: list[tuple[Path, int]] = [(root_path, 0)]
        inspected = 0
        while stack and inspected < 500 and len(found) < 5:
            cur_dir, depth = stack.pop()
            try:
                with os.scandir(cur_dir) as it:
                    for entry in it:
                        inspected += 1
                        if inspected > 500:
                            break
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False) and entry.name.casefold() == target_cf:
                            found.append(os.path.relpath(entry.path, str(root_path)))
                        elif entry.is_dir(follow_symlinks=False) and depth < 3:
                            stack.append((Path(entry.path), depth + 1))
            except OSError:
                continue
        return found

    def _build_target(
        self,
        elig: EligibleDocumentFile,
        *,
        sel_source: SelectionSource,
        existing_doc_id: str | None = None,
    ) -> DocumentTarget:
        mod_iso = (
            datetime.fromtimestamp(elig.modified_ns / 1_000_000_000, tz=timezone.utc).isoformat(timespec="seconds")
            if elig.modified_ns
            else datetime.now(timezone.utc).isoformat(timespec="seconds")
        )
        crt_iso = (
            datetime.fromtimestamp(elig.created_ns / 1_000_000_000, tz=timezone.utc).isoformat(timespec="seconds")
            if elig.created_ns
            else None
        )
        now_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
        doc = DocumentTarget(
            document_id=existing_doc_id or f"doc_{uuid.uuid4().hex[:12]}",
            session_id=self._ctx_store.session_id,
            root_id=elig.root.root_id,
            relative_path=elig.relative_path,
            display_name=elig.target_abs.name,
            document_type=elig.document_type,
            extension=elig.extension,
            file_identity=elig.file_identity,
            parent_identity=elig.parent_identity,
            size_bytes=elig.size_bytes,
            modified_at_utc=mod_iso,
            created_at_utc=crt_iso,
            selection_source=sel_source,
            observed_at_utc=now_utc,
            expires_at_monotonic=time.monotonic() + float(self._docs_cfg.context_ttl_seconds),
            resolved_root_path=elig.root_abs,
            resolved_parent_path=elig.parent_abs,
            resolved_target_path=elig.target_abs,
        )
        self.remember_target(doc)
        return doc
