"""Public facade (`text`) coordinating bounded file-text editing and verified GUI Unicode typing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.schema import FilesConfig, TextGuiConfig
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.file_control.editing.editing_service import (
    TextEditExecutionResult,
    TextEditingService,
)
from jarvis_lite.tools.file_control.editing.models import (
    OccurrencePolicy,
    TextOperation,
    TextReadResult,
)
from jarvis_lite.tools.files import FileToolService
from jarvis_lite.tools.text_control.models import GuiTargetInspection, GuiTypingResult
from jarvis_lite.tools.text_control.typing_service import GuiTypingService


class TextToolService:
    """Service-layer facade exposing Part 4.3 plain-text editing and GUI Unicode typing."""

    def __init__(
        self,
        *,
        file_tool_service: FileToolService | None = None,
        config_manager: ConfigurationManager | None = None,
        files_config: FilesConfig | None = None,
        text_gui_config: TextGuiConfig | None = None,
        project_root: Path | None = None,
        known_folder_resolver: Any = None,
        home_dir: Path | None = None,
        session_id: str = "default",
        confirmation_coordinator: ToolConfirmationCoordinator | None = None,
        typing_service: GuiTypingService | None = None,
    ) -> None:
        self._project_root = project_root or (
            getattr(config_manager, "_project_root", None) if config_manager is not None else None
        ) or resolve_project_root()
        if file_tool_service is not None:
            self._files = file_tool_service
            cfg_files = file_tool_service.search_service.config
        elif files_config is not None:
            cfg_files = files_config
            self._files = FileToolService(
                files_config=cfg_files,
                project_root=self._project_root,
                known_folder_resolver=known_folder_resolver,
                home_dir=home_dir,
                session_id=session_id,
                confirmation_coordinator=confirmation_coordinator,
            )
        else:
            mgr = config_manager or ConfigurationManager(project_root=self._project_root)
            if not config_manager:
                mgr.load()
            cfg = mgr.get_config()
            cfg_files = cfg.files
            if text_gui_config is None:
                text_gui_config = cfg.text_gui
            self._files = FileToolService(
                config_manager=mgr,
                files_config=cfg_files,
                project_root=self._project_root,
                known_folder_resolver=known_folder_resolver,
                home_dir=home_dir,
                session_id=session_id,
                confirmation_coordinator=confirmation_coordinator,
            )

        if text_gui_config is None:
            mgr2 = config_manager or ConfigurationManager(project_root=self._project_root)
            if config_manager is None:
                mgr2.load()
            text_gui_config = mgr2.get_config().text_gui

        self._editing = TextEditingService(
            config=cfg_files,
            root_registry=self._files.search_service.root_registry,
            search_service=self._files.search_service,
            confirmation_coordinator=confirmation_coordinator or self._files.mutation_service.confirmation_coordinator,
            project_root=self._project_root,
            session_id=session_id,
        )
        self._typing = typing_service or GuiTypingService(config=text_gui_config)

    @property
    def editing_service(self) -> TextEditingService:
        return self._editing

    @property
    def typing_service(self) -> GuiTypingService:
        return self._typing

    def set_session_id(self, session_id: str) -> None:
        self._files.set_session_id(session_id)
        self._editing.set_session_id(session_id)

    def read_text(self, **kwargs: Any) -> TextReadResult | dict[str, Any]:
        return self._editing.read_text(**kwargs)

    def create_text(self, **kwargs: Any) -> TextEditExecutionResult:
        return self._editing.create_text(**kwargs)

    def initialize_text(self, **kwargs: Any) -> TextEditExecutionResult:
        return self._editing.edit_text(operation=TextOperation.INITIALIZE_TEXT, **kwargs)

    def append_text(self, **kwargs: Any) -> TextEditExecutionResult:
        return self._editing.edit_text(operation=TextOperation.APPEND_TEXT, **kwargs)

    def replace_text(
        self,
        *,
        occurrence: str = "unspecified",
        **kwargs: Any,
    ) -> TextEditExecutionResult:
        pol = OccurrencePolicy(occurrence.lower())
        return self._editing.edit_text(operation=TextOperation.REPLACE_TEXT, occurrence=pol, **kwargs)

    def replace_content(self, **kwargs: Any) -> TextEditExecutionResult:
        return self._editing.edit_text(operation=TextOperation.REPLACE_CONTENT, **kwargs)

    def preview_edit(
        self,
        *,
        operation: str,
        **kwargs: Any,
    ) -> TextEditExecutionResult:
        op = TextOperation(operation.lower())
        if op == TextOperation.CREATE_TEXT:
            return self._editing.create_text(dry_run=True, **kwargs)
        occ = kwargs.pop("occurrence", "unspecified")
        if op == TextOperation.REPLACE_TEXT:
            return self._editing.edit_text(
                operation=op,
                occurrence=OccurrencePolicy(str(occ).lower()),
                dry_run=True,
                **kwargs,
            )
        return self._editing.edit_text(operation=op, dry_run=True, **kwargs)

    def last_edit(self) -> dict[str, Any]:
        return self._editing.last_edit()

    def type_text(self, **kwargs: Any) -> GuiTypingResult:
        return self._typing.type_text(**kwargs)

    def inspect_target(self, **kwargs: Any) -> GuiTargetInspection:
        return self._typing.inspect_target(**kwargs)


def read_text(**kwargs: Any) -> Any:
    return TextToolService().read_text(**kwargs)


def create_text(**kwargs: Any) -> TextEditExecutionResult:
    return TextToolService().create_text(**kwargs)


def initialize_text(**kwargs: Any) -> TextEditExecutionResult:
    return TextToolService().initialize_text(**kwargs)


def append_text(**kwargs: Any) -> TextEditExecutionResult:
    return TextToolService().append_text(**kwargs)


def replace_text(**kwargs: Any) -> TextEditExecutionResult:
    return TextToolService().replace_text(**kwargs)


def replace_content(**kwargs: Any) -> TextEditExecutionResult:
    return TextToolService().replace_content(**kwargs)


def type_text(**kwargs: Any) -> GuiTypingResult:
    return TextToolService().type_text(**kwargs)
