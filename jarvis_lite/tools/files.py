"""Public facade for JARVIS Lite Phase 04 Part 4.1 scoped file search tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.schema import FilesConfig
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.file_control.models import (
    EntryTypeFilter,
    FileSearchRequest,
    FileSearchSummary,
    MatchMode,
    SortOrder,
)
from jarvis_lite.tools.file_control.mutations.mutation_service import (
    FileMutationService,
    MutationExecutionResult,
)
from jarvis_lite.tools.file_control.search_filters import parse_human_size_bytes
from jarvis_lite.tools.file_control.search_service import FileSearchService


class FileToolService:
    """Service-layer facade bound to ConfigurationManager or explicit FilesConfig."""

    def __init__(
        self,
        *,
        config_manager: ConfigurationManager | None = None,
        files_config: FilesConfig | None = None,
        project_root: Path | None = None,
        known_folder_resolver: Any = None,
        home_dir: Path | None = None,
        session_id: str = "default",
        confirmation_coordinator: ToolConfirmationCoordinator | None = None,
    ) -> None:
        self._project_root = project_root or (
            config_manager.project_root if config_manager is not None else resolve_project_root()
        )
        if files_config is not None:
            cfg = files_config
        elif config_manager is not None:
            cfg = config_manager.get_config().files
        else:
            mgr = ConfigurationManager(project_root=self._project_root)
            cfg = mgr.load().config.files

        self._service = FileSearchService(
            config=cfg,
            project_root=self._project_root,
            known_folder_resolver=known_folder_resolver,
            home_dir=home_dir,
            session_id=session_id,
        )
        self._mutation_service = FileMutationService(
            config=cfg,
            root_registry=self._service.root_registry,
            search_service=self._service,
            confirmation_coordinator=confirmation_coordinator,
            project_root=self._project_root,
            session_id=session_id,
        )

    @property
    def search_service(self) -> FileSearchService:
        return self._service

    @property
    def mutation_service(self) -> FileMutationService:
        return self._mutation_service

    def set_session_id(self, session_id: str) -> None:
        self._service.set_session_id(session_id)
        self._mutation_service.set_session_id(session_id)

    def list_roots(self) -> dict[str, Any]:
        roots = self._service.list_roots()
        return {
            "enabled": self._service.config.enabled,
            "roots": [r.to_dict(include_personal_paths=True) for r in roots],
            "approved_count": sum(1 for r in roots if r.is_searchable),
        }

    def find(
        self,
        *,
        root: str | None = None,
        subpath: str | None = None,
        query: str | None = None,
        match_mode: str = "contains",
        extension: str | None = None,
        file_type: str | None = None,
        entry_type: str = "any",
        min_size_bytes: int | str | None = None,
        max_size_bytes: int | str | None = None,
        modified_after: str | None = None,
        modified_before: str | None = None,
        modified_window: str | None = None,
        latest: bool = False,
        sort_by: str = "relevance",
        max_depth: int | None = None,
        limit: int | None = None,
        timeout_seconds: float | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
    ) -> FileSearchSummary:
        min_b = parse_human_size_bytes(min_size_bytes) if min_size_bytes is not None else None
        max_b = parse_human_size_bytes(max_size_bytes) if max_size_bytes is not None else None
        req = FileSearchRequest(
            root=root,
            subpath=subpath,
            query=query,
            match_mode=MatchMode(match_mode.lower()),
            extension=extension,
            file_type=file_type,
            entry_type=EntryTypeFilter(entry_type.lower()),
            min_size_bytes=min_b,
            max_size_bytes=max_b,
            modified_after=modified_after,
            modified_before=modified_before,
            modified_window=modified_window,
            latest=latest,
            sort_by=SortOrder(sort_by.lower()),
            max_depth=max_depth,
            limit=limit,
            timeout_seconds=timeout_seconds,
            dry_run=dry_run,
        )
        return self._service.find(req, cancel_token=cancel_token)

    def list_directory(
        self,
        *,
        root: str,
        subpath: str | None = None,
        entry_type: str = "any",
        sort_by: str = "name_asc",
        limit: int | None = None,
        timeout_seconds: float | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
    ) -> FileSearchSummary:
        return self._service.list_directory(
            root=root,
            subpath=subpath,
            entry_type=EntryTypeFilter(entry_type.lower()),
            sort_by=SortOrder(sort_by.lower()),
            limit=limit,
            timeout_seconds=timeout_seconds,
            dry_run=dry_run,
            cancel_token=cancel_token,
        )

    def find_latest(
        self,
        *,
        root: str | None = None,
        extension: str | None = None,
        file_type: str | None = None,
        limit: int = 5,
        max_depth: int | None = None,
        timeout_seconds: float | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
    ) -> FileSearchSummary:
        return self._service.find_latest(
            root=root,
            extension=extension,
            file_type=file_type,
            limit=limit,
            max_depth=max_depth,
            timeout_seconds=timeout_seconds,
            dry_run=dry_run,
            cancel_token=cancel_token,
        )

    def get_metadata(
        self,
        *,
        index: int | None = None,
        path: str | None = None,
        snapshot_id: str | None = None,
        root: str | None = None,
        dry_run: bool = False,
    ) -> Any:
        return self._service.get_metadata(
            index=index,
            path=path,
            snapshot_id=snapshot_id,
            root=root,
            dry_run=dry_run,
        )

    def search_status(self) -> dict[str, Any]:
        return self._service.get_search_status()

    def clear_search_context(self) -> dict[str, Any]:
        cleared = self._service.clear_search_context()
        return {"cleared_snapshots": cleared}

    def create_folder(
        self,
        path: str | None = None,
        *,
        root: str | None = None,
        relative_parent: str = "",
        name: str | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
    ) -> MutationExecutionResult:
        return self._mutation_service.create_folder(
            path=path,
            root=root,
            relative_parent=relative_parent,
            name=name,
            dry_run=dry_run,
            cancel_token=cancel_token,
        )

    def create_file(
        self,
        path: str | None = None,
        *,
        root: str | None = None,
        relative_parent: str = "",
        name: str | None = None,
        default_text_extension: str | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
    ) -> MutationExecutionResult:
        return self._mutation_service.create_file(
            path=path,
            root=root,
            relative_parent=relative_parent,
            name=name,
            default_text_extension=default_text_extension,
            dry_run=dry_run,
            cancel_token=cancel_token,
        )

    def rename_file(
        self,
        *,
        new_name: str,
        root: str | None = None,
        source_relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        confirmation_reference: str | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
    ) -> MutationExecutionResult:
        return self._mutation_service.rename(
            expected_entry_type="file",
            new_name=new_name,
            root=root,
            source_relative_path=source_relative_path,
            index=index,
            snapshot_id=snapshot_id,
            confirmation_reference=confirmation_reference,
            dry_run=dry_run,
            cancel_token=cancel_token,
        )

    def rename_folder(
        self,
        *,
        new_name: str,
        root: str | None = None,
        source_relative_path: str | None = None,
        index: int | None = None,
        snapshot_id: str | None = None,
        confirmation_reference: str | None = None,
        dry_run: bool = False,
        cancel_token: Any = None,
    ) -> MutationExecutionResult:
        return self._mutation_service.rename(
            expected_entry_type="directory",
            new_name=new_name,
            root=root,
            source_relative_path=source_relative_path,
            index=index,
            snapshot_id=snapshot_id,
            confirmation_reference=confirmation_reference,
            dry_run=dry_run,
            cancel_token=cancel_token,
        )

    def inspect_mutation(self, **kwargs: Any) -> dict[str, Any]:
        return self._mutation_service.inspect_mutation(**kwargs)

    def last_mutation(self) -> dict[str, Any]:
        return self._mutation_service.last_mutation()

    def mutation_capabilities(self) -> dict[str, Any]:
        return self._mutation_service.get_capabilities()


def find(**kwargs: Any) -> FileSearchSummary:
    """Convenience entry point matching blueprint checkpoint `files.find(root=..., extension=...)`."""
    return FileToolService().find(**kwargs)


def list_roots() -> dict[str, Any]:
    return FileToolService().list_roots()


def list_directory(**kwargs: Any) -> FileSearchSummary:
    return FileToolService().list_directory(**kwargs)


def find_latest(**kwargs: Any) -> FileSearchSummary:
    return FileToolService().find_latest(**kwargs)


def get_metadata(**kwargs: Any) -> Any:
    return FileToolService().get_metadata(**kwargs)


def create_folder(path: str | None = None, **kwargs: Any) -> MutationExecutionResult:
    """Compatibility entry point matching blueprint checkpoint `files.create_folder(path)`."""
    return FileToolService().mutation_service.create_folder(path=path, **kwargs)


def create_file(path: str | None = None, **kwargs: Any) -> MutationExecutionResult:
    """Safe exclusive empty-file creation entry point."""
    return FileToolService().mutation_service.create_file(path=path, **kwargs)


def rename_file(**kwargs: Any) -> MutationExecutionResult:
    return FileToolService().mutation_service.rename(expected_entry_type="file", **kwargs)


def rename_folder(**kwargs: Any) -> MutationExecutionResult:
    return FileToolService().mutation_service.rename(expected_entry_type="directory", **kwargs)
