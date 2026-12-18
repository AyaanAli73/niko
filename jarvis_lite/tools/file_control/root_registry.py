"""Approved root registry separating known-folder discovery from explicit authorization."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from pathlib import Path

from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.known_folders import discover_known_folder
from jarvis_lite.tools.file_control.models import ApprovedRoot, RootApprovalState, RootSource
from jarvis_lite.tools.file_control.path_validator import (
    is_remote_or_unc_path,
    validate_custom_root_candidate,
)
from jarvis_lite.tools.file_control.protected_paths import is_drive_root, is_protected_path
from jarvis_lite.tools.file_control.reparse_guard import (
    has_reparse_ancestor,
    inspect_path_reparse_state,
)

DEFAULT_ROOT_ALIASES: dict[str, tuple[str, ...]] = {
    "desktop": ("desktop", "desk", "डेस्कटॉप"),
    "documents": ("documents", "document", "docs", "my documents", "डॉक्यूमेंट्स"),
    "downloads": ("downloads", "download", "down", "डाउनलोड्स"),
}


class ApprovedRootRegistry:
    """Resolves, validates, and governs access to approved filesystem roots."""

    def __init__(
        self,
        config: FilesConfig,
        *,
        project_root: Path | None = None,
        known_folder_resolver: Callable[[str], str | None] | None = None,
        home_dir: Path | None = None,
    ) -> None:
        self._config = config
        self._project_root = project_root
        self._known_folder_resolver = known_folder_resolver
        self._home_dir = home_dir

    def list_roots(self) -> list[ApprovedRoot]:
        """Return live root entries for Desktop, Documents, Downloads, and configured custom roots."""
        results: list[ApprovedRoot] = []

        for rid in ("desktop", "documents", "downloads"):
            root_cfg = self._config.roots.get(rid)
            configured_approved = bool(root_cfg.approved) if root_cfg is not None else False
            override_path = (root_cfg.path or "").strip() if root_cfg is not None else ""
            aliases = DEFAULT_ROOT_ALIASES[rid]
            if root_cfg and root_cfg.aliases:
                aliases = tuple(dict.fromkeys([*aliases, *(a.lower() for a in root_cfg.aliases)]))

            if override_path:
                results.append(
                    self._evaluate_custom_or_override_root(
                        root_id=rid,
                        display_name=rid.title(),
                        aliases=aliases,
                        raw_path=override_path,
                        configured_approved=configured_approved,
                        source=RootSource.USER_CONFIGURED_CUSTOM,
                    )
                )
            else:
                disc = discover_known_folder(
                    rid,
                    resolver_fn=self._known_folder_resolver,
                    home_dir=self._home_dir,
                )
                results.append(
                    self._evaluate_known_discovery(
                        disc=disc,
                        aliases=aliases,
                        configured_approved=configured_approved,
                    )
                )

        # Optional custom roots added under config.roots beyond desktop/documents/downloads
        for rid, root_cfg in self._config.roots.items():
            low = rid.strip().lower()
            if low in {"desktop", "documents", "downloads"}:
                continue
            aliases = tuple(dict.fromkeys([low, *(a.lower() for a in root_cfg.aliases)]))
            results.append(
                self._evaluate_custom_or_override_root(
                    root_id=low,
                    display_name=low.replace("_", " ").title(),
                    aliases=aliases,
                    raw_path=root_cfg.path,
                    configured_approved=bool(root_cfg.approved),
                    source=RootSource.USER_CONFIGURED_CUSTOM,
                )
            )

        return results

    def _evaluate_known_discovery(
        self,
        *,
        disc,
        aliases: tuple[str, ...],
        configured_approved: bool,
    ) -> ApprovedRoot:
        p = disc.resolved_path
        remote = is_remote_or_unc_path(p) if p is not None else False
        rep_ancestor = False
        if p is not None and not self._config.allow_reparse_point_traversal:
            rep_ancestor, _ = has_reparse_ancestor(p)
        is_rep = disc.is_reparse_point or rep_ancestor

        protected_hit = False
        protected_reason = ""
        if p is not None:
            protected_hit, reason = is_protected_path(p, project_root=self._project_root)
            protected_reason = reason or ""

        if not self._config.enabled:
            state = RootApprovalState.DISABLED
            msg = "File search feature '[files].enabled' is disabled."
        elif p is None or (disc.source == RootSource.UNVERIFIED_FALLBACK and not disc.exists):
            state = RootApprovalState.MISSING_ON_DISK
            msg = disc.error or f"Known folder '{disc.display_name}' was not found on disk."
        elif remote and not self._config.allow_remote_roots:
            state = RootApprovalState.INVALID_OR_UNSAFE
            msg = "Remote/UNC known folder path is blocked by policy."
        elif protected_hit or is_drive_root(p):
            state = RootApprovalState.INVALID_OR_UNSAFE
            msg = protected_reason or "Resolved path targets a protected or drive-root location."
        elif is_rep and not self._config.allow_reparse_point_traversal:
            state = RootApprovalState.INVALID_OR_UNSAFE
            msg = "Known folder or ancestor uses a symbolic link/junction (blocked by policy)."
        elif not disc.exists or not disc.is_directory:
            state = RootApprovalState.MISSING_ON_DISK
            msg = f"Directory for '{disc.display_name}' does not exist."
        elif not configured_approved:
            state = RootApprovalState.UNAPPROVED
            msg = f"Root '{disc.root_id}' is discovered on disk but not approved in '[files.roots.{disc.root_id}]'."
        else:
            state = RootApprovalState.APPROVED
            msg = f"Approved root '{disc.root_id}' is ready."

        return ApprovedRoot(
            root_id=disc.root_id,
            display_name=disc.display_name,
            aliases=aliases,
            raw_path=disc.raw_path or "",
            resolved_path=p,
            source=disc.source,
            approval_state=state,
            configured_approved=configured_approved,
            exists=disc.exists,
            is_directory=disc.is_directory,
            is_reparse_point=is_rep,
            is_remote_or_unc=remote,
            reason=msg,
        )

    def _evaluate_custom_or_override_root(
        self,
        *,
        root_id: str,
        display_name: str,
        aliases: tuple[str, ...],
        raw_path: str,
        configured_approved: bool,
        source: RootSource,
    ) -> ApprovedRoot:
        try:
            cand = validate_custom_root_candidate(
                raw_path,
                project_root=self._project_root,
                allow_reparse_points=self._config.allow_reparse_point_traversal,
                allow_remote_roots=self._config.allow_remote_roots,
            )
        except FileControlError as exc:
            return ApprovedRoot(
                root_id=root_id,
                display_name=display_name,
                aliases=aliases,
                raw_path=raw_path,
                resolved_path=None,
                source=source,
                approval_state=RootApprovalState.INVALID_OR_UNSAFE,
                configured_approved=configured_approved,
                exists=False,
                is_directory=False,
                is_reparse_point=exc.error_code == "REPARSE_POINT_SKIPPED",
                is_remote_or_unc="UNC" in exc.message or "Remote" in exc.message,
                reason=exc.message,
            )

        exists = False
        is_dir = False
        try:
            st = os.lstat(cand)
            exists = True
            is_dir = stat.S_ISDIR(st.st_mode)
        except OSError:
            pass
        rep = inspect_path_reparse_state(cand).is_reparse_or_symlink
        remote = is_remote_or_unc_path(cand)

        if not self._config.enabled:
            state = RootApprovalState.DISABLED
            msg = "File search feature '[files].enabled' is disabled."
        elif not exists or not is_dir:
            state = RootApprovalState.MISSING_ON_DISK
            msg = f"Configured directory for '{root_id}' does not exist."
        elif rep and not self._config.allow_reparse_point_traversal:
            state = RootApprovalState.INVALID_OR_UNSAFE
            msg = "Configured directory uses a symbolic link or junction."
        elif not configured_approved:
            state = RootApprovalState.UNAPPROVED
            msg = f"Root '{root_id}' is not approved in configuration (approved = false)."
        else:
            state = RootApprovalState.APPROVED
            msg = f"Approved root '{root_id}' is ready."

        return ApprovedRoot(
            root_id=root_id,
            display_name=display_name,
            aliases=aliases,
            raw_path=raw_path,
            resolved_path=cand,
            source=source,
            approval_state=state,
            configured_approved=configured_approved,
            exists=exists,
            is_directory=is_dir,
            is_reparse_point=rep,
            is_remote_or_unc=remote,
            reason=msg,
        )

    def resolve_requested_roots(self, root_name: str | None = None) -> list[ApprovedRoot]:
        """Resolve an optional root alias or return all approved roots; fails closed if none approved."""
        all_roots = self.list_roots()

        if not self._config.enabled:
            raise FileControlError(
                "FILES_FEATURE_DISABLED",
                "Scoped file search is disabled in configuration ('[files].enabled = false').",
                remediation="Set [files].enabled = true and approve desired roots in config/config.toml.",
            )

        if root_name is not None and root_name.strip():
            req = root_name.strip().lower()
            matched: ApprovedRoot | None = None
            for r in all_roots:
                if req == r.root_id or req in r.aliases:
                    matched = r
                    break
            if matched is None:
                raise FileControlError(
                    "ROOT_NOT_FOUND",
                    f"Search root '{root_name}' is not a recognized approved directory.",
                    details={"requested_root": req},
                    remediation="Use an approved root such as Desktop, Documents, or Downloads.",
                )
            if matched.approval_state == RootApprovalState.UNAPPROVED:
                raise FileControlError(
                    "ROOT_NOT_APPROVED",
                    f"Root '{matched.display_name}' is not approved for search in configuration.",
                    details={"root_id": matched.root_id},
                    remediation=f"Set [files.roots.{matched.root_id}].approved = true if you want JARVIS to search it.",
                )
            if matched.approval_state == RootApprovalState.INVALID_OR_UNSAFE:
                raise FileControlError(
                    "ROOT_INVALID",
                    matched.reason or f"Root '{matched.display_name}' failed security validation.",
                    details={"root_id": matched.root_id},
                )
            if matched.approval_state == RootApprovalState.MISSING_ON_DISK:
                raise FileControlError(
                    "ROOT_UNAVAILABLE",
                    matched.reason or f"Root '{matched.display_name}' is unavailable on disk.",
                    details={"root_id": matched.root_id},
                )
            return [matched]

        searchable = [r for r in all_roots if r.is_searchable]
        if not searchable:
            unapproved_ids = [r.root_id for r in all_roots if r.approval_state == RootApprovalState.UNAPPROVED]
            if unapproved_ids:
                raise FileControlError(
                    "ROOT_APPROVAL_REQUIRED",
                    "No search roots are currently approved (all roots require explicit approval).",
                    details={"unapproved_roots": unapproved_ids},
                    remediation="Approve Desktop, Documents, or Downloads in [files.roots.*] configuration.",
                )
            raise FileControlError(
                "ROOT_UNAVAILABLE",
                "No valid, existing approved roots are available for file search.",
            )
        return searchable
