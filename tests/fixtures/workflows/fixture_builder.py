"""Harmless temporary workflow sandbox factory matching Section 70 fixtures cleanly."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.config.schema import EffectiveConfigSnapshot
from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
    ApplicationDiscoveryResult,
    ApplicationLaunchResult,
    ApplicationLaunchStatus,
    DiscoveryAvailability,
    LaunchMethod,
    ProcessRecord,
    WindowObservation,
)
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.context import ExecutionContext, create_trusted_context
from jarvis_lite.tools.document_control.associations import RegisteredHandlerInfo
from jarvis_lite.tools.document_control.document_launcher import (
    RawLaunchResult,
    SafeDocumentLauncher,
)
from jarvis_lite.tools.document_control.models import DocumentLaunchOutcome
from jarvis_lite.tools.document_control.verification import verify_document_launch
from jarvis_lite.tools.document_control.viewer_registry import DocumentViewerRegistry
from jarvis_lite.tools.documents import DocumentToolService
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.file_control.known_folders import KNOWN_FOLDER_GUIDS
from jarvis_lite.tools.files import FileToolService
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.text import TextToolService
from jarvis_lite.tools.workflows import WorkflowToolService
from tests.fixtures.documents.fixture_builder import build_minimal_pdf_bytes


class StubWorkflowAppRegistry:
    """Fake ApplicationRegistry returning configurable availability & deterministic stubs."""

    def __init__(self, available_exes: dict[str, Path] | None = None) -> None:
        self._avail = dict(available_exes or {})
        self._aliases = {
            "vscode": "vscode",
            "vs code": "vscode",
            "visual studio code": "vscode",
            "notepad": "notepad",
            "chrome": "google_chrome",
            "google_chrome": "google_chrome",
            "edge": "microsoft_edge",
            "microsoft_edge": "microsoft_edge",
        }

    def get(self, app_id: str) -> ApplicationDefinition | None:
        if app_id not in {"vscode", "notepad", "google_chrome", "microsoft_edge"}:
            return None
        exe = self._avail[app_id].name if app_id in self._avail else f"{app_id}.exe"
        return ApplicationDefinition(
            app_id=app_id,
            display_name=app_id.replace("_", " ").title(),
            category=ApplicationCategory.DEVELOPMENT if app_id == "vscode" else ApplicationCategory.BROWSER,
            aliases=tuple(k for k, v in self._aliases.items() if v == app_id),
            expected_executable_names=(exe,),
            expected_process_names=(exe,),
        )

    def resolve_alias(self, alias: str) -> ApplicationDefinition | None:
        aid = self._aliases.get(" ".join(alias.strip().lower().split()))
        return self.get(aid) if aid else None

    def discover_one(self, app_id: str, force_refresh: bool = False) -> ApplicationDiscoveryResult | None:
        _ = force_refresh
        defn = self.get(app_id)
        if defn is None:
            return None
        p = self._avail.get(app_id)
        if p is not None and p.is_file():
            return ApplicationDiscoveryResult(
                app_id=app_id,
                availability=DiscoveryAvailability.AVAILABLE,
                launch_method=LaunchMethod.DIRECT_EXECUTABLE,
                executable_path=str(p),
                discovery_source="stub",
            )
        return ApplicationDiscoveryResult(
            app_id=app_id,
            availability=DiscoveryAvailability.NOT_INSTALLED,
            discovery_source="stub",
        )


class StubAppToolService:
    """Fake ApplicationToolService preventing real GUI app launches during unit & fixture runs."""

    def __init__(
        self,
        *,
        registry: StubWorkflowAppRegistry,
        fail_aliases: set[str] | None = None,
        status_override: ApplicationLaunchStatus | None = None,
    ) -> None:
        self.registry = registry
        self.fail_aliases = {a.lower() for a in (fail_aliases or set())}
        self.status_override = status_override
        self.launched: list[str] = []

    def open(self, alias_or_id: str, **kwargs: Any) -> ApplicationLaunchResult:
        _ = kwargs
        defn = self.registry.resolve_alias(alias_or_id) or self.registry.get(alias_or_id)
        if defn is None:
            return ApplicationLaunchResult(
                request_id="stub",
                app_id=None,
                display_name=alias_or_id,
                status=ApplicationLaunchStatus.INVALID_APPLICATION,
                error_code="INVALID_APPLICATION",
                message=f"Unknown app '{alias_or_id}'.",
            )
        if alias_or_id.strip().lower() in self.fail_aliases or defn.app_id in self.fail_aliases:
            return ApplicationLaunchResult(
                request_id="stub",
                app_id=defn.app_id,
                display_name=defn.display_name,
                status=ApplicationLaunchStatus.FAILED,
                error_code="APPLICATION_LAUNCH_FAILED",
                message=f"Simulated launch failure for '{defn.display_name}'.",
            )
        disc = self.registry.discover_one(defn.app_id)
        if disc is None or disc.availability != DiscoveryAvailability.AVAILABLE:
            return ApplicationLaunchResult(
                request_id="stub",
                app_id=defn.app_id,
                display_name=defn.display_name,
                status=ApplicationLaunchStatus.NOT_INSTALLED,
                error_code="NOT_INSTALLED",
                message=f"'{defn.display_name}' is not installed.",
            )
        self.launched.append(defn.app_id)
        st = self.status_override or ApplicationLaunchStatus.LAUNCHED_VERIFIED
        return ApplicationLaunchResult(
            request_id="stub",
            app_id=defn.app_id,
            display_name=defn.display_name,
            status=st,
            launch_method="DIRECT_EXECUTABLE",
            launched_pid=8100 + len(self.launched),
            verified_pids=[8100 + len(self.launched)],
            verified_window_ids=[9100 + len(self.launched)] if st == ApplicationLaunchStatus.LAUNCHED_VERIFIED else [],
            message=f"Launched '{defn.display_name}' (stubbed).",
        )


@dataclass
class WorkflowSandbox:
    root_tmp: Path
    project_root: Path
    approved_projects_dir: Path
    approved_downloads_dir: Path
    approved_documents_dir: Path
    read_only_dir: Path
    outside_dir: Path
    existing_project_main_bytes: bytes
    outside_bytes: bytes
    sample_pdf_path: Path
    tool_registry: ToolRegistry
    tool_executor: ToolExecutor
    workflow_service: WorkflowToolService
    app_service: StubAppToolService
    file_service: FileToolService
    text_service: TextToolService
    document_service: DocumentToolService
    context: ExecutionContext
    opened_documents: list[str] = field(default_factory=list)


def build_workflow_sandbox(
    tmp_path: Path,
    *,
    workflows_enabled: bool = True,
    projects_approved: bool = True,
    projects_write: bool = True,
    downloads_approved: bool = True,
    documents_approved: bool = True,
    source_creation_enabled: bool = True,
    source_editing_enabled: bool = True,
    source_opening_enabled: bool = True,
    vscode_installed: bool = True,
    fail_app_aliases: set[str] | None = None,
    verify_document_open_in_sandbox: bool = False,
    session_id: str = "wf_sandbox_sess",
) -> WorkflowSandbox:
    """Construct complete isolated temp sandbox with real file/text/document services and mocked GUI launchers."""
    workspace_root = Path(__file__).resolve().parents[3]
    proj_root = tmp_path / "jarvis_ws"
    # Copy trusted templates + reviewed builtin JSON definitions cleanly into temp workspace
    (proj_root / "config" / "workflows").mkdir(parents=True, exist_ok=True)
    for wf_json in (workspace_root / "config" / "workflows").glob("*.json"):
        (proj_root / "config" / "workflows" / wf_json.name).write_bytes(wf_json.read_bytes())
    for rel_tmpl in (
        Path("assets/templates/python/main.py.txt"),
        Path("assets/templates/web/index.html.txt"),
        Path("assets/templates/web/style.css.txt"),
        Path("assets/templates/web/script.js.txt"),
    ):
        dst = proj_root / rel_tmpl
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((workspace_root / rel_tmpl).read_bytes())

    fix_base = tmp_path / "workflow_fixture"
    ap_proj = fix_base / "approved_projects"
    ap_dl = fix_base / "approved_downloads"
    ap_docs = fix_base / "approved_documents"
    ro_dir = fix_base / "read_only_root"
    out_dir = fix_base / "outside_approved_root"
    for d in (ap_proj / "ExistingProject", ap_dl, ap_docs, ro_dir, out_dir):
        d.mkdir(parents=True, exist_ok=True)

    existing_bytes = b'print("Preserve existing project intact!")\r\n'
    (ap_proj / "ExistingProject" / "main.py").write_bytes(existing_bytes)

    pdf_bytes = build_minimal_pdf_bytes(["JARVIS Phase 04 Exit Gate PDF Fixture"])
    sample_pdf = ap_dl / "sample_document.pdf"
    sample_pdf.write_bytes(pdf_bytes)

    (ap_docs / "notes.txt").write_text("Approved notes file.\r\n", encoding="utf-8")
    (ro_dir / "readonly.txt").write_text("Read-only file.\r\n", encoding="utf-8")
    outside_bytes = b"Must remain untouched outside approved roots.\r\n"
    (out_dir / "must_not_change.txt").write_bytes(outside_bytes)

    # Fake viewer/editor executables inside tmp_path/bin
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    avail_exes: dict[str, Path] = {}
    for aid, ename in (
        ("notepad", "notepad.exe"),
        ("google_chrome", "chrome.exe"),
        ("microsoft_edge", "msedge.exe"),
    ):
        p = bin_dir / ename
        p.write_bytes(b"")
        avail_exes[aid] = p
    if vscode_installed:
        vp = bin_dir / "Code.exe"
        vp.write_bytes(b"")
        avail_exes["vscode"] = vp

    guid_map = {
        KNOWN_FOLDER_GUIDS["downloads"][1].upper(): str(ap_dl),
        KNOWN_FOLDER_GUIDS["documents"][1].upper(): str(ap_docs),
        KNOWN_FOLDER_GUIDS["desktop"][1].upper(): str(tmp_path / "empty_desktop"),
    }
    (tmp_path / "empty_desktop").mkdir(parents=True, exist_ok=True)

    def _kf_resolver(g: str) -> str | None:
        return guid_map.get(g.upper())

    raw = get_default_config_dict()
    raw["automation"]["enabled"] = True
    raw["applications"]["enabled"] = True
    raw["audio"]["enabled"] = True
    raw["files"]["enabled"] = True
    raw["files"]["mutations"]["enabled"] = True
    raw["files"]["mutations"]["allow_source_file_creation"] = source_creation_enabled
    raw["files"]["text"]["enabled"] = True
    raw["files"]["text"]["allow_source_file_editing"] = source_editing_enabled
    raw["documents"]["enabled"] = True
    raw["documents"]["allow_source_editor_opening"] = source_opening_enabled
    raw["workflows"]["enabled"] = workflows_enabled

    raw["files"]["roots"]["downloads"].update(
        {
            "approved": downloads_approved,
            "path": str(ap_dl) if downloads_approved else "",
            "allow_document_open": downloads_approved,
            "allow_content_read": downloads_approved,
        }
    )
    raw["files"]["roots"]["documents"].update(
        {
            "approved": documents_approved,
            "path": str(ap_docs) if documents_approved else "",
            "allow_create_folder": documents_approved,
            "allow_create_file": documents_approved,
            "allow_rename_file": documents_approved,
            "allow_rename_folder": documents_approved,
            "allow_content_read": documents_approved,
            "allow_content_initialize": documents_approved,
            "allow_content_append": documents_approved,
            "allow_document_open": documents_approved,
        }
    )
    raw["files"]["roots"]["projects"] = {
        "approved": projects_approved,
        "path": str(ap_proj) if projects_approved else "",
        "aliases": ["projects"],
        "allow_create_folder": projects_write,
        "allow_create_file": projects_write,
        "allow_rename_file": projects_write,
        "allow_rename_folder": projects_write,
        "allow_content_read": projects_approved,
        "allow_content_initialize": projects_write,
        "allow_content_append": projects_write,
        "allow_content_replace": False,
        "allow_content_edit": projects_write,
        "allow_document_open": projects_approved,
        "allow_pdf_extract": False,
    }
    raw["files"]["roots"]["readonly"] = {
        "approved": True,
        "path": str(ro_dir),
        "aliases": ["readonly"],
        "allow_create_folder": False,
        "allow_create_file": False,
        "allow_rename_file": False,
        "allow_rename_folder": False,
        "allow_content_read": True,
        "allow_content_initialize": False,
        "allow_content_append": False,
        "allow_content_replace": False,
        "allow_content_edit": False,
        "allow_document_open": True,
        "allow_pdf_extract": False,
    }

    cfg = build_config_from_dict(raw)
    snap = EffectiveConfigSnapshot(
        config=cfg,
        requested_profile="auto",
        recommended_hardware_profile="balanced",
        effective_profile="balanced",
    )

    t_reg = ToolRegistry()
    register_builtin_tools(t_reg, finalize=True)
    t_exec = ToolExecutor(t_reg)

    conf_coord = ToolConfirmationCoordinator(ttl_seconds=60.0)
    f_svc = FileToolService(
        files_config=cfg.files,
        project_root=proj_root,
        known_folder_resolver=_kf_resolver,
        home_dir=fix_base,
        session_id=session_id,
        confirmation_coordinator=conf_coord,
    )
    txt_svc = TextToolService(
        file_tool_service=f_svc,
        files_config=cfg.files,
        text_gui_config=cfg.text_gui,
        project_root=proj_root,
        session_id=session_id,
        confirmation_coordinator=conf_coord,
    )

    opened_docs: list[str] = []
    stub_app_reg = StubWorkflowAppRegistry(avail_exes)
    stub_app_svc = StubAppToolService(registry=stub_app_reg, fail_aliases=fail_app_aliases)
    viewers = DocumentViewerRegistry(
        app_registry=stub_app_reg,  # type: ignore[arg-type]
        assoc_probe_fn=lambda ext: RegisteredHandlerInfo(
            ext,
            str(avail_exes["microsoft_edge"] if ext == ".pdf" else avail_exes["notepad"]),
            "Microsoft Edge" if ext == ".pdf" else "Notepad",
            "MSEdgePDF" if ext == ".pdf" else "txtfile",
            "stub",
        ),
    )
    launcher = SafeDocumentLauncher(
        shellexec_fn=lambda doc, par: (opened_docs.append(f"shellexec:{doc.name}"), RawLaunchResult(True, None, False))[1],
        popen_fn=lambda exe, doc: (opened_docs.append(f"{exe.name}:{doc.name}"), RawLaunchResult(True, 9912, True))[1],
    )

    @dataclass(frozen=True)
    class _StubWin(WindowObservation):
        title: str = ""

    def _fast_verify_launch(**kwargs: Any) -> DocumentLaunchOutcome:
        tgt = kwargs["target"]
        vw = kwargs["viewer"]
        raw_res = kwargs["raw"]
        title = f"{tgt.display_name} - {vw.display_name}" if verify_document_open_in_sandbox else vw.display_name
        return verify_document_launch(
            target=tgt,
            viewer=vw,
            raw=raw_res,
            timeout_seconds=0.1,
            process_finder=lambda exes, expected_exe_path=None: [
                ProcessRecord(pid=9912, name=vw.executable_path.name if vw.executable_path else "viewer.exe", exe_path=str(vw.executable_path or ""))
            ],
            window_finder=lambda pids: [_StubWin(hwnd=7001, pid=9912, is_visible=True, title=title)],
            sleep_fn=lambda _: None,
        )

    doc_svc = DocumentToolService(
        file_tool_service=f_svc,
        files_config=cfg.files,
        docs_config=cfg.documents,
        perf_config=cfg.performance,
        project_root=proj_root,
        session_id=session_id,
        app_registry=stub_app_reg,  # type: ignore[arg-type]
        viewer_registry=viewers,
        launcher=launcher,
        verify_launch_fn=_fast_verify_launch,
    )
    wf_svc = WorkflowToolService(
        tool_registry=t_reg,
        workflows_config=cfg.workflows,
        project_root=proj_root,
    )

    class _MockCfgMgr:
        _project_root = proj_root

        def get_config(self) -> Any:
            return cfg

        def get_snapshot(self) -> EffectiveConfigSnapshot:
            return snap

    ctx = create_trusted_context(
        session_id=session_id,
        config_snapshot=snap,
        confirmation_service=conf_coord,
        services={
            "config_manager": _MockCfgMgr(),
            "tool_registry": t_reg,
            "tool_executor": t_exec,
            "apps": stub_app_svc,
            "files": f_svc,
            "text": txt_svc,
            "documents": doc_svc,
            "workflows": wf_svc,
            "confirmation_coordinator": conf_coord,
        },
    )
    t_exec.register_cancel_hook(wf_svc.cancel_active_workflow)

    return WorkflowSandbox(
        root_tmp=tmp_path,
        project_root=proj_root,
        approved_projects_dir=ap_proj,
        approved_downloads_dir=ap_dl,
        approved_documents_dir=ap_docs,
        read_only_dir=ro_dir,
        outside_dir=out_dir,
        existing_project_main_bytes=existing_bytes,
        outside_bytes=outside_bytes,
        sample_pdf_path=sample_pdf,
        tool_registry=t_reg,
        tool_executor=t_exec,
        workflow_service=wf_svc,
        app_service=stub_app_svc,
        file_service=f_svc,
        text_service=txt_svc,
        document_service=doc_svc,
        context=ctx,
        opened_documents=opened_docs,
    )
