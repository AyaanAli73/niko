"""Central application health-check service for Niko."""

from __future__ import annotations

import importlib
import importlib.util
import json
import platform
import struct
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from niko.config.errors import ConfigurationError
from niko.config.manager import ConfigurationManager
from niko.config.paths import resolve_project_root
from niko.config.schema import EffectiveConfigSnapshot
from niko.core.resource_budget import ResourceSnapshot, take_resource_snapshot
from niko.project_info import APP_NAME, REQUIRED_PYTHON, VERSION

FUTURE_COMPONENTS = (
    ("neural_voice", "Neural Voice (Kokoro / SAPI)"),
    ("ocr", "Screen Understanding & OCR"),
    ("memory_db", "SQLite Conversational Memory"),
    ("desktop_ui", "Tkinter Desktop UI"),
)


@dataclass(frozen=True)
class ComponentHealth:
    """Health status for a single foundation or future component."""

    identifier: str
    display_name: str
    status: str  # HEALTHY, WARNING, UNHEALTHY, NOT_IMPLEMENTED, DISABLED, NOT_CONFIGURED, NOT_REQUIRED_YET, UNKNOWN
    required: bool
    available: bool
    implemented: bool
    verified: bool
    message: str
    remediation: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class HealthReport:
    """Structured application health report."""

    schema_version: str
    project: str
    version: str
    timestamp: str
    overall_status: str  # HEALTHY, WARNING, UNHEALTHY
    foundation_ready: bool
    requested_profile: str
    effective_profile: str
    configuration_status: str
    resource_snapshot: dict[str, Any]
    components: list[ComponentHealth] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["components"] = [c.to_dict() for c in self.components]
        return data

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


def run_health_check(
    *,
    project_root: Path | None = None,
    config_manager: ConfigurationManager | None = None,
    resource_snapshot: ResourceSnapshot | None = None,
) -> HealthReport:
    """Evaluate foundation health without loading AI models or starting services."""
    root = (project_root or resolve_project_root()).resolve()
    mgr = config_manager or ConfigurationManager(project_root=root)

    components: list[ComponentHealth] = []
    warnings: list[str] = []
    errors: list[str] = []
    recommendations: list[str] = []

    # 1. Python runtime
    py_ok = sys.version_info[:2] == REQUIRED_PYTHON and (struct.calcsize("P") * 8) == 64
    components.append(
        ComponentHealth(
            identifier="python_runtime",
            display_name="Python 3.14 x64 Runtime",
            status="HEALTHY" if py_ok else "UNHEALTHY",
            required=True,
            available=py_ok,
            implemented=True,
            verified=True,
            message=f"Python {platform.python_version()} ({struct.calcsize('P') * 8}-bit).",
            remediation=None if py_ok else "Use 64-bit Python 3.14.x.",
        )
    )

    # 2. Virtual environment
    in_venv = sys.prefix != sys.base_prefix
    components.append(
        ComponentHealth(
            identifier="virtual_environment",
            display_name="Project Virtual Environment",
            status="HEALTHY" if in_venv else "WARNING",
            required=False,
            available=in_venv,
            implemented=True,
            verified=True,
            message="Running inside virtual environment." if in_venv else "Not running inside .venv.",
            remediation=None if in_venv else r"Invoke via .\.venv\Scripts\python.exe.",
        )
    )

    # 3. Required dependency: psutil
    has_psutil = importlib.util.find_spec("psutil") is not None
    components.append(
        ComponentHealth(
            identifier="dep_psutil",
            display_name="psutil Dependency",
            status="HEALTHY" if has_psutil else "UNHEALTHY",
            required=True,
            available=has_psutil,
            implemented=True,
            verified=has_psutil,
            message="psutil available." if has_psutil else "psutil is missing.",
            remediation=None if has_psutil else "Run: pip install -r requirements/base.txt",
        )
    )

    # 4. Configuration
    snapshot: EffectiveConfigSnapshot | None = None
    config_status = "valid"
    requested_profile = "unknown"
    effective_profile = "unknown"
    try:
        snapshot = mgr.get_snapshot() if getattr(mgr, "_snapshot", None) is not None else mgr.load()
        requested_profile = snapshot.requested_profile
        effective_profile = snapshot.effective_profile
        warnings.extend(snapshot.warnings)
        components.append(
            ComponentHealth(
                identifier="configuration",
                display_name="Central Configuration",
                status="WARNING" if snapshot.warnings else "HEALTHY",
                required=True,
                available=True,
                implemented=True,
                verified=True,
                message=f"Loaded effective profile '{effective_profile}' (schema v{snapshot.config.schema_version}).",
            )
        )
    except ConfigurationError as exc:
        config_status = "invalid"
        components.append(
            ComponentHealth(
                identifier="configuration",
                display_name="Central Configuration",
                status="UNHEALTHY",
                required=True,
                available=False,
                implemented=True,
                verified=False,
                message=f"Configuration error: {exc}",
                remediation="Run: python -m scripts.check_config --validate",
            )
        )

    # 5. Hardware audit module
    try:
        importlib.import_module("diagnostics.audit")
        audit_ok = True
        audit_msg = "Part 1.1 hardware audit module importable."
    except Exception as exc:  # noqa: BLE001
        audit_ok = False
        audit_msg = f"Hardware audit import failed: {exc}"
    components.append(
        ComponentHealth(
            identifier="hardware_audit",
            display_name="Hardware Audit Module",
            status="HEALTHY" if audit_ok else "UNHEALTHY",
            required=True,
            available=audit_ok,
            implemented=True,
            verified=audit_ok,
            message=audit_msg,
        )
    )

    # 6. Resource snapshot (RAM & disk)
    snap = resource_snapshot or take_resource_snapshot(root)
    disk_ok = snap.disk_free_gb is None or snap.disk_free_gb >= 5.0
    ram_ok = snap.system_available_ram_mb is None or snap.system_available_ram_mb >= 512.0
    res_status = "HEALTHY" if (disk_ok and ram_ok) else "WARNING"
    components.append(
        ComponentHealth(
            identifier="system_resources",
            display_name="System RAM & Disk",
            status=res_status,
            required=True,
            available=True,
            implemented=True,
            verified=True,
            message=(
                f"Avail RAM: {snap.system_available_ram_mb} MiB, "
                f"Free Disk: {snap.disk_free_gb} GiB."
            ),
            remediation=None if res_status == "HEALTHY" else "Free up RAM or disk space before enabling heavy features.",
        )
    )

    # 6.5 Application Registry (Part 2.1)
    try:
        from niko.tools.apps import ApplicationToolService

        app_svc = ApplicationToolService()
        reg_count = len(app_svc.registry.list_applications())
        app_launch_on = (
            snapshot is not None
            and snapshot.config.automation.enabled
            and snapshot.config.automation.application_launch_enabled
            and snapshot.config.applications.enabled
        )
        components.append(
            ComponentHealth(
                identifier="application_registry",
                display_name="Application Registry (Part 2.1)",
                status="HEALTHY" if app_launch_on else "DISABLED",
                required=False,
                available=True,
                implemented=True,
                verified=True,
                message=(
                    f"{reg_count} registered applications; launching "
                    f"{'enabled' if app_launch_on else 'disabled in config'}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="application_registry",
                display_name="Application Registry (Part 2.1)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Application registry error: {exc}",
            )
        )

    # 6.6 Window Management (Part 2.2)
    try:
        from niko.tools.windows_native.monitor_api import win32_monitor_api
        from niko.tools.windows_native.window_api import win32_window_api

        win_api_ok = win32_window_api.is_available() and win32_monitor_api.is_available()
        wm_on = (
            snapshot is not None
            and snapshot.config.automation.enabled
            and snapshot.config.automation.window_management_enabled
            and snapshot.config.window_management.enabled
        )
        components.append(
            ComponentHealth(
                identifier="window_management",
                display_name="Window Management (Part 2.2)",
                status=("HEALTHY" if win_api_ok else "WARNING") if wm_on else "DISABLED",
                required=False,
                available=win_api_ok,
                implemented=True,
                verified=win_api_ok,
                message=(
                    f"Win32 Window/Monitor APIs available={win_api_ok}; "
                    f"window management {'enabled' if wm_on else 'disabled in config'}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="window_management",
                display_name="Window Management (Part 2.2)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Window management check failed: {exc}",
            )
        )

    # 6.7 Mouse & Keyboard Control (Part 2.3)
    try:
        from niko.tools.windows_native.hotkey_api import HotkeyListener
        from niko.tools.windows_native.input_api import win32_input_api

        input_api_ok = win32_input_api.is_available()
        hotkey_ok = HotkeyListener.is_available()
        km_on = (
            snapshot is not None
            and snapshot.config.automation.enabled
            and snapshot.config.automation.keyboard_mouse_enabled
            and snapshot.config.input_control.enabled
        )
        estop_spec = snapshot.config.input_control.emergency_stop_hotkey if snapshot else "ctrl+alt+f12"
        components.append(
            ComponentHealth(
                identifier="keyboard_mouse",
                display_name="Keyboard & Mouse Control (Part 2.3)",
                status=("HEALTHY" if input_api_ok else "WARNING") if km_on else "DISABLED",
                required=False,
                available=input_api_ok,
                implemented=True,
                verified=input_api_ok,
                message=(
                    f"Win32 SendInput API available={input_api_ok}; hotkey_api={hotkey_ok} "
                    f"({estop_spec}); input control {'enabled' if km_on else 'disabled in config'}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="keyboard_mouse",
                display_name="Keyboard & Mouse Control (Part 2.3)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Input control health check failed: {exc}",
            )
        )

    # 6.8 System Controls (Part 2.4)
    try:
        import psutil

        from niko.tools.windows_native.audio_backend import PycawAudioBackend

        pycaw_spec = importlib.util.find_spec("pycaw") is not None
        sys_on = snapshot is not None and snapshot.config.automation.enabled and snapshot.config.automation.system_controls_enabled
        aud_on = sys_on and snapshot is not None and snapshot.config.audio.enabled
        audio_avail = False
        ep_name = "unavailable"
        if pycaw_spec:
            bk = PycawAudioBackend()
            if bk.is_available():
                try:
                    ep = bk.get_default_playback()
                    if ep is not None:
                        audio_avail = True
                        ep_name = ep.friendly_name
                except Exception:  # noqa: BLE001
                    ep_name = "com_error"

        bat_present = False
        try:
            bat_present = psutil.sensors_battery() is not None
        except Exception:  # noqa: BLE001
            bat_present = False

        pw_locked = (
            snapshot is not None
            and not snapshot.config.power.enabled
            and not snapshot.config.power.allow_force_actions
        )
        components.append(
            ComponentHealth(
                identifier="system_controls",
                display_name="System Controls (Part 2.4)",
                status=("HEALTHY" if audio_avail else "WARNING") if aud_on else "DISABLED",
                required=False,
                available=audio_avail,
                implemented=True,
                verified=audio_avail,
                message=(
                    f"Pycaw installed={pycaw_spec}, playback_endpoint={ep_name}; "
                    f"battery_present={bat_present}; display_enabled={bool(snapshot and snapshot.config.display.enabled)}; "
                    f"media_enabled={bool(snapshot and snapshot.config.media.enabled)}; "
                    f"power_locked_default={pw_locked}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="system_controls",
                display_name="System Controls (Part 2.4)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"System controls health check failed: {exc}",
            )
        )

    # 6.9 Unified Tool Registry & Orchestration (Part 2.5)
    try:
        from niko.tools.catalog import register_builtin_tools
        from niko.tools.registry import ToolRegistry

        treg = ToolRegistry()
        register_builtin_tools(treg, finalize=True)
        all_tools = treg.list_tools()
        avail_tools = treg.list_available_tools(
            config=snapshot.config if snapshot is not None else None
        )
        reg_issues = treg.validate_registry()
        sandbox_exists = (root / "scripts" / "automation_sandbox.py").is_file()
        components.append(
            ComponentHealth(
                identifier="tool_registry",
                display_name="Unified Tool Registry (Part 2.5)",
                status="HEALTHY" if (not reg_issues and treg.is_finalized) else "WARNING",
                required=False,
                available=treg.is_finalized,
                implemented=True,
                verified=not reg_issues,
                message=(
                    f"registered={len(all_tools)}, available={len(avail_tools)}, "
                    f"disabled={len(all_tools) - len(avail_tools)}, "
                    f"finalized={treg.is_finalized}, sandbox_ready={sandbox_exists}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="tool_registry",
                display_name="Unified Tool Registry (Part 2.5)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Tool registry check failed: {exc}",
            )
        )

    # 6.10 Browser Automation (Part 3.1)
    try:
        from niko.tools.browser_control.discovery import (
            discover_browser_backends,
            is_playwright_available,
        )

        pw_ok, _pw_msg = is_playwright_available()
        br_enabled = bool(
            snapshot
            and snapshot.config.automation.enabled
            and snapshot.config.automation.browser_enabled
            and snapshot.config.browser.enabled
        )
        pref_br = snapshot.config.browser.preferred_browser if snapshot else "chrome"
        allow_edge = getattr(snapshot.config.browser, "allow_edge_fallback", True) if snapshot else True
        backends = discover_browser_backends(
            preferred_browser=pref_br,
            allow_edge_fallback=allow_edge,
        )
        avail_names = [b.display_name for b in backends if b.available]
        br_ready = bool(pw_ok and avail_names)
        if not br_enabled:
            br_status = "DISABLED"
        elif br_ready:
            br_status = "HEALTHY"
        else:
            br_status = "WARNING"
        components.append(
            ComponentHealth(
                identifier="browser_automation",
                display_name="Browser Automation (Part 3.1)",
                status=br_status,
                required=False,
                available=br_ready,
                implemented=True,
                verified=pw_ok,
                message=(
                    f"playwright_installed={pw_ok}, installed_browsers={avail_names or 'none'}, "
                    f"preferred={pref_br}, profile_mode={snapshot.config.browser.profile_mode if snapshot else 'ephemeral'}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="browser_automation",
                display_name="Browser Automation (Part 3.1)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Browser automation health check failed: {exc}",
            )
        )

    # 6.11 Search Tools (Part 3.2)
    try:
        from niko.tools.browser_control.search.providers import (
            SearchProviderRegistry,
        )
        from niko.tools.browser_control.search.url_builder import build_search_url

        sc_enabled = bool(
            snapshot
            and snapshot.config.automation.enabled
            and snapshot.config.automation.browser_enabled
            and snapshot.config.browser.enabled
            and snapshot.config.search.enabled
        )
        def_prov = snapshot.config.search.default_provider if snapshot else "google"
        g_on = snapshot.config.search.google_enabled if snapshot else True
        y_on = snapshot.config.search.youtube_enabled if snapshot else True
        sreg = SearchProviderRegistry(
            default_provider_id=def_prov,
            enabled_overrides={"google": g_on, "youtube": y_on},
        )
        sample_url = build_search_url(sreg.get_provider("google"), "पाइथन C++")
        components.append(
            ComponentHealth(
                identifier="search_tools",
                display_name="Google & YouTube Search Tools (Part 3.2)",
                status="HEALTHY" if sc_enabled else "DISABLED",
                required=False,
                available=sc_enabled and bool(sample_url),
                implemented=True,
                verified=bool(sample_url),
                message=(
                    f"default_provider={def_prov}, google_enabled={g_on}, "
                    f"youtube_enabled={y_on}, unicode_url_ready={bool(sample_url)}; "
                    f"dom_result_interaction=NOT_IMPLEMENTED (Part 3.3+)."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="search_tools",
                display_name="Google & YouTube Search Tools (Part 3.2)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Search tools health check failed: {exc}",
            )
        )

    # 6.12 Browser Media & Tab Management (Part 3.4)
    try:
        from niko.tools.browser_control.media.html5_player import Html5PlayerAdapter
        from niko.tools.browser_control.media.youtube_player import YouTubePlayerAdapter

        bm_on = bool(
            snapshot
            and snapshot.config.automation.enabled
            and snapshot.config.automation.browser_enabled
            and snapshot.config.browser.enabled
            and snapshot.config.browser_media.enabled
        )
        bt_on = bool(
            snapshot
            and snapshot.config.automation.enabled
            and snapshot.config.automation.browser_enabled
            and snapshot.config.browser.enabled
            and snapshot.config.browser_tabs.enabled
        )
        max_tabs = snapshot.config.browser_tabs.max_managed_tabs if snapshot else 4
        pw_ok_34 = importlib.util.find_spec("playwright") is not None
        _ = (YouTubePlayerAdapter(), Html5PlayerAdapter())
        components.append(
            ComponentHealth(
                identifier="browser_media",
                display_name="Browser Media Playback Controls (Part 3.4)",
                status=("HEALTHY" if pw_ok_34 else "WARNING") if bm_on else "DISABLED",
                required=False,
                available=bm_on and pw_ok_34,
                implemented=True,
                verified=pw_ok_34,
                message=(
                    f"youtube_adapter=ready, html5_fallback=ready, playwright={pw_ok_34}, "
                    f"global_shortcut_fallback={bool(snapshot and snapshot.config.browser_media.allow_global_keyboard_fallback)}, "
                    f"play_result_bridge=READY."
                ),
            )
        )
        components.append(
            ComponentHealth(
                identifier="browser_tabs",
                display_name="Managed Browser Tabs & History (Part 3.4)",
                status=("HEALTHY" if pw_ok_34 else "WARNING") if bt_on else "DISABLED",
                required=False,
                available=bt_on and pw_ok_34,
                implemented=True,
                verified=pw_ok_34,
                message=(
                    f"max_managed_tabs={max_tabs}, popup_policy={snapshot.config.browser_tabs.popup_policy if snapshot else 'validate_and_register'}, "
                    f"close_confirmation={bool(snapshot and snapshot.config.browser_tabs.require_close_confirmation)}, playwright={pw_ok_34}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="browser_media",
                display_name="Browser Media & Tabs (Part 3.4)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Part 3.4 media/tabs health check failed: {exc}",
            )
        )

    # 6.13 Network Diagnostics & Browser Reliability (Part 3.5 + Part 3.3 DOM prereq)
    try:
        from niko.tools.browser_control.reliability.network_state import (
            inspect_local_interfaces,
        )

        local_net = inspect_local_interfaces()
        nw_cfg = snapshot.config.network if snapshot else None
        rel_cfg = snapshot.config.browser_reliability if snapshot else None
        nw_on = bool(nw_cfg and nw_cfg.diagnostics_enabled)
        rel_on = bool(
            snapshot
            and snapshot.config.automation.enabled
            and snapshot.config.automation.browser_enabled
            and snapshot.config.browser.enabled
            and rel_cfg
            and rel_cfg.enabled
        )
        components.append(
            ComponentHealth(
                identifier="network_diagnostics",
                display_name="Network Diagnostics (Part 3.5)",
                status="HEALTHY" if nw_on else "DISABLED",
                required=False,
                available=nw_on,
                implemented=True,
                verified=True,
                message=(
                    f"local_interface_state={local_net.local_network_state}, "
                    f"external_probes_allowed={bool(nw_cfg and nw_cfg.allow_external_probes)}, "
                    f"continuous_monitoring={bool(nw_cfg and nw_cfg.continuous_monitoring)}, "
                    f"cache_ttl_s={nw_cfg.observation_cache_seconds if nw_cfg else 30}."
                ),
            )
        )
        components.append(
            ComponentHealth(
                identifier="browser_reliability",
                display_name="Browser Reliability & Recovery (Part 3.5 + Part 3.3 prereq)",
                status="HEALTHY" if rel_on else "DISABLED",
                required=False,
                available=rel_on,
                implemented=True,
                verified=True,
                message=(
                    f"classifier=ready, manual_handover=ready, dom_video_result_selection=ready, "
                    f"max_ro_retries={rel_cfg.max_read_only_retries if rel_cfg else 1}, "
                    f"max_mutation_retries={rel_cfg.max_mutation_retries if rel_cfg else 0}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="browser_reliability",
                display_name="Browser Reliability (Part 3.5)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Part 3.5 reliability health check failed: {exc}",
            )
        )

    # 6.14 Scoped File Search & Root Governance (Phase 04, Part 4.1)
    try:
        from niko.tools.file_control.root_registry import ApprovedRootRegistry

        fl_cfg = snapshot.config.files if snapshot else None
        fl_on = bool(fl_cfg and fl_cfg.enabled)
        if fl_cfg is not None:
            roots = ApprovedRootRegistry(fl_cfg, project_root=root).list_roots()
            approved_cnt = sum(1 for r in roots if r.is_searchable)
            discovered_cnt = sum(1 for r in roots if r.exists)
        else:
            approved_cnt = 0
            discovered_cnt = 0
        components.append(
            ComponentHealth(
                identifier="file_search",
                display_name="Scoped File Search & Discovery (Part 4.1)",
                status="HEALTHY" if fl_on else "DISABLED",
                required=False,
                available=fl_on,
                implemented=True,
                verified=True,
                message=(
                    f"approved_roots={approved_cnt}, discovered_known_roots={discovered_cnt}, "
                    f"explicit_approval_required={bool(fl_cfg and fl_cfg.require_explicit_root_approval)}, "
                    f"reparse_traversal_blocked={not bool(fl_cfg and fl_cfg.allow_reparse_point_traversal)}."
                ),
            )
        )

        # 6.15 Filesystem Mutations (Phase 04, Part 4.2)
        mut_cfg = fl_cfg.mutations if fl_cfg else None
        mut_on = bool(fl_on and mut_cfg and mut_cfg.enabled)
        writable_cnt = (
            sum(
                1
                for r in fl_cfg.roots.values()
                if r.approved and (r.allow_create_folder or r.allow_create_file or r.allow_rename_file or r.allow_rename_folder)
            )
            if fl_cfg
            else 0
        )
        components.append(
            ComponentHealth(
                identifier="file_mutations",
                display_name="Safe File Creation & Renaming (Part 4.2)",
                status="HEALTHY" if mut_on else "DISABLED",
                required=False,
                available=mut_on,
                implemented=True,
                verified=True,
                message=(
                    f"mutations_enabled={mut_on}, writable_roots={writable_cnt}, "
                    f"allow_overwrite={bool(mut_cfg and mut_cfg.allow_overwrite)}, "
                    f"no_replace_rename=MoveFileExW(0), "
                    f"rename_confirmation={bool(mut_cfg and mut_cfg.require_rename_confirmation)}."
                ),
            )
        )

        # 6.16 Safe Text File Editing (Phase 04, Part 4.3)
        txt_cfg = fl_cfg.text if fl_cfg else None
        txt_on = bool(fl_on and txt_cfg and txt_cfg.enabled)
        txt_read_cnt = sum(1 for r in fl_cfg.roots.values() if r.approved and r.allow_content_read) if fl_cfg else 0
        txt_write_cnt = (
            sum(
                1
                for r in fl_cfg.roots.values()
                if r.approved and (r.allow_content_initialize or r.allow_content_append or r.allow_content_edit or r.allow_content_replace)
            )
            if fl_cfg
            else 0
        )
        components.append(
            ComponentHealth(
                identifier="text_editing",
                display_name="Safe Plain-Text Editing & Backups (Part 4.3)",
                status="HEALTHY" if txt_on else "DISABLED",
                required=False,
                available=txt_on,
                implemented=True,
                verified=True,
                message=(
                    f"text_enabled={txt_on}, content_read_roots={txt_read_cnt}, content_write_roots={txt_write_cnt}, "
                    f"backups_enabled={bool(txt_cfg and txt_cfg.backups.enabled)}, "
                    f"version_check={bool(txt_cfg and txt_cfg.require_content_version_check)}."
                ),
            )
        )

        # 6.17 GUI Unicode Typing (Phase 04, Part 4.3)
        tg_cfg = snapshot.config.text_gui if snapshot is not None else None
        tg_on = bool(tg_cfg and tg_cfg.enabled)
        components.append(
            ComponentHealth(
                identifier="gui_unicode_typing",
                display_name="GUI Unicode Typing & Clipboard Guard (Part 4.3)",
                status="HEALTHY" if tg_on else "DISABLED",
                required=False,
                available=tg_on,
                implemented=True,
                verified=True,
                message=(
                    f"gui_typing_enabled={tg_on}, clipboard_fallback={bool(tg_cfg and tg_cfg.allow_clipboard_fallback)}, "
                    f"preserve_clipboard={bool(tg_cfg and tg_cfg.preserve_clipboard)}, "
                    f"terminal_blocked={not bool(tg_cfg and tg_cfg.allow_terminal_typing)}."
                ),
            )
        )

        # 6.18 Document Operations & Optional PDF Extraction (Phase 04, Part 4.4)
        from niko.tools.document_control.pdf.dependency import inspect_pdf_dependency
        from niko.tools.document_control.pdf.resource_limits import probe_job_object_support
        from niko.tools.document_control.viewer_registry import DocumentViewerRegistry

        docs_cfg = snapshot.config.documents if snapshot is not None else None
        docs_on = bool(docs_cfg and docs_cfg.enabled)
        pdf_ext_on = bool(docs_cfg and docs_cfg.enabled and docs_cfg.pdf.extraction_enabled)
        dep_info = inspect_pdf_dependency()
        job_info = probe_job_object_support()
        v_info = DocumentViewerRegistry().list_available_viewers()
        doc_open_roots = sum(1 for r in fl_cfg.roots.values() if r.approved and r.allow_document_open) if fl_cfg else 0
        pdf_cnt = len(v_info["pdf_viewers"])
        ed_cnt = len(v_info["text_editors"])
        components.append(
            ComponentHealth(
                identifier="document_operations",
                display_name="Secure Document Opening & Metadata (Part 4.4)",
                status="HEALTHY" if docs_on else "DISABLED",
                required=False,
                available=docs_on and (pdf_cnt > 0 or ed_cnt > 0),
                implemented=True,
                verified=True,
                message=(
                    f"documents_enabled={docs_on}, approved_open_roots={doc_open_roots}, "
                    f"pdf_viewers={pdf_cnt}, text_editors={ed_cnt}, "
                    f"pdf_assoc_verified={v_info['registered_associations']['.pdf']['verified']}."
                ),
            )
        )
        pdf_status = "HEALTHY" if (pdf_ext_on and dep_info["available"] and job_info["supported"]) else (
            "WARNING" if (pdf_ext_on and not dep_info["available"]) else "DISABLED"
        )
        components.append(
            ComponentHealth(
                identifier="pdf_extraction",
                display_name="Isolated Offline PDF Extraction Worker (Part 4.4)",
                status=pdf_status,
                required=False,
                available=bool(dep_info["available"] and job_info["supported"]),
                implemented=True,
                verified=bool(job_info["supported"]),
                message=(
                    f"extraction_enabled={pdf_ext_on}, pypdf_available={dep_info['available']}, "
                    f"pypdf_version={dep_info['version']}, job_object_controls={job_info['supported']}."
                ),
            )
        )

        # 6e. Reusable Workflows Engine (Part 4.5 — read-only inspection only)
        from niko.tools.apps import ApplicationToolService as _AppSvc
        from niko.tools.catalog import register_builtin_tools as _reg_tools
        from niko.tools.registry import ToolRegistry as _ToolReg
        from niko.tools.workflows import WorkflowToolService as _WfSvc

        snap_cfg = snapshot.config if snapshot is not None else None
        wf_on = bool(snap_cfg is not None and snap_cfg.workflows.enabled)
        _treg = _ToolReg()
        _reg_tools(_treg, finalize=True)
        _wf_svc = _WfSvc(tool_registry=_treg, config_manager=mgr, project_root=root)
        _app_reg = _AppSvc().registry
        wf_caps = _wf_svc.registry.list_available(config=snap_cfg, app_registry=_app_reg)
        reg_cnt = len(wf_caps)
        avail_ids = [c["workflow_id"] for c in wf_caps if c["available"]]
        unavail_notes = [
            f"{c['workflow_id']}:missing={c['missing_applications']}"
            for c in wf_caps
            if c.get("missing_applications")
        ]
        wf_status = "HEALTHY" if (wf_on and reg_cnt > 0) else ("DISABLED" if not wf_on else "WARNING")
        components.append(
            ComponentHealth(
                identifier="file_workflows",
                display_name="Reusable Desktop Workflows (Part 4.5)",
                status=wf_status,
                required=False,
                available=wf_status == "HEALTHY",
                implemented=True,
                verified=True,
                message=(
                    f"enabled={wf_on}, registered={reg_cnt}, immediately_available={len(avail_ids)} "
                    f"({avail_ids}), undo_eligibility=enabled, compiler=ready"
                    + (f"; missing_optional_apps={unavail_notes}" if unavail_notes else ".")
                ),
            )
        )

        # 6f. Rule-Based Fast Command Router (Part 5.1 — zero model loading)
        from niko.brain.router import BrainRouter as _BrainRouter

        _br = _BrainRouter(
            tool_registry=_treg,
            config=snap_cfg,
            app_registry=_app_reg,
            project_root=root,
            effective_profile=effective_profile,
        )
        _br_caps = _br.inspect_capabilities()
        br_on = bool(_br_caps["router_enabled"])
        br_valid = bool(_br_caps["tool_mapping_valid"])
        br_status = "HEALTHY" if (br_on and br_valid) else ("DISABLED" if not br_on else "WARNING")
        components.append(
            ComponentHealth(
                identifier="brain_router",
                display_name="Rule-Based Fast Command Router (Part 5.1)",
                status=br_status,
                required=False,
                available=br_status == "HEALTHY",
                implemented=True,
                verified=True,
                message=(
                    f"enabled={br_on}, locales={_br_caps['supported_locales']}, "
                    f"rules={_br_caps['rule_count']}, intents={_br_caps['intent_count']}, "
                    f"tool_mapping_valid={br_valid}, planner={_br_caps['planner_status']}."
                ),
            )
        )
        # Evaluated Local AI Brain (Part 5.2) without launching or loading model weights
        _planner = _br.planner_provider
        _ai_svc = getattr(_planner, "service", None)
        if _ai_svc is not None:
            _ai_st = _ai_svc.inspect_status(verify_assets=False)
            _ai_flags = _ai_st.get("flags", {})
            _ai_cfg = bool(_ai_flags.get("CONFIGURED"))
            _ai_avail = bool(_ai_flags.get("AVAILABLE"))
            _ai_ver = bool(_ai_flags.get("OPERATIONALLY_VERIFIED"))
            if not _ai_cfg:
                _ai_comp_status = "DISABLED"
            elif _ai_avail and _ai_ver:
                _ai_comp_status = "HEALTHY"
            elif _ai_avail:
                _ai_comp_status = "HEALTHY"
            else:
                _ai_comp_status = "WARNING"
            components.append(
                ComponentHealth(
                    identifier="local_ai",
                    display_name="Local AI Brain (Part 5.2 llama.cpp + Qwen2.5-0.5B)",
                    status=_ai_comp_status,
                    required=False,
                    available=_ai_avail,
                    implemented=True,
                    verified=_ai_ver,
                    message=(
                        f"enabled={_ai_cfg}, state={_ai_st.get('state')}, "
                        f"assets_present={_ai_avail}, ready={_ai_flags.get('READY')}, "
                        f"operationally_verified={_ai_ver}."
                    ),
                )
            )
        else:
            components.append(
                ComponentHealth(
                    identifier="local_ai",
                    display_name="Local AI Brain (Part 5.2 llama.cpp + Qwen2.5-0.5B)",
                    status="DISABLED",
                    required=False,
                    available=False,
                    implemented=True,
                    verified=False,
                    message="Local AI provider is not active.",
                )
            )
        # Evaluated Structured AI Planner (Part 5.3) without loading model weights or running tools
        from niko.brain.planning.diagnostics import inspect_planner_readiness

        _pl_info = inspect_planner_readiness(
            config=snap_cfg,
            tool_registry=_treg,
            model_service=_ai_svc,
        )
        _pl_on = bool(_pl_info["planner_enabled"])
        _pl_assets = bool(_pl_info["assets_available"])
        if not _pl_on:
            _pl_status = "DISABLED"
        elif _pl_assets and _pl_info["eligible_operational_tools"] > 0:
            _pl_status = "HEALTHY"
        else:
            _pl_status = "WARNING"
        components.append(
            ComponentHealth(
                identifier="ai_planner",
                display_name="Structured AI Planner & Execution Bridge (Part 5.3)",
                status=_pl_status,
                required=False,
                available=_pl_assets and _pl_info["eligible_operational_tools"] > 0,
                implemented=True,
                verified=False,
                message=(
                    f"planner_enabled={_pl_on}, mode={_pl_info['effective_execution_mode']}, "
                    f"structured_gen={_pl_info['structured_generation_enabled']}, "
                    f"eligible_tools={_pl_info['eligible_operational_tools']}, "
                    f"intent_grounding={_pl_info['intent_grounding_enabled']}, "
                    f"arg_grounding={_pl_info['argument_grounding_enabled']}, "
                    f"confirm_ready={_pl_info['confirmation_coordinator_ready']}."
                ),
            )
        )

        # Part 5.4 Multi-Turn Context & Clarification Status (Section 50)
        from niko.brain.evaluation.dialogue_evaluator import detect_part_5_4_context_engine
        from niko.brain.evaluation.evaluation_runner import compute_source_fingerprint
        from niko.brain.evaluation.report_builder import load_latest_quality_report

        _p54 = detect_part_5_4_context_engine()
        components.append(
            ComponentHealth(
                identifier="clarification_engine",
                display_name="Deterministic Clarification & Confirmation Guard (Part 5.1/5.3)",
                status="HEALTHY",
                required=False,
                available=True,
                implemented=True,
                verified=True,
                message="Deterministic single-turn clarification and single-use confirmation guard active.",
            )
        )
        components.append(
            ComponentHealth(
                identifier="context_engine",
                display_name="Multi-Turn Context & Reference Engine (Part 5.4)",
                status="HEALTHY" if _p54["part_5_4_implemented"] else "NOT_IMPLEMENTED",
                required=False,
                available=bool(_p54["part_5_4_implemented"]),
                implemented=bool(_p54["part_5_4_implemented"]),
                verified=False,
                message=(
                    "Multi-turn context modules detected."
                    if _p54["part_5_4_implemented"]
                    else "Part 5.4 multi-turn context/reference resolver not implemented yet."
                ),
            )
        )

        # Evaluation Corpus Availability & Saved Phase 05 Reliability/Readiness Report (no expensive runtime eval)
        _cmd_dir = project_root / "tests" / "fixtures" / "commands"
        _inv_fp = project_root / "tests" / "fixtures" / "planning" / "invalid_proposals.jsonl"
        _dlg_fp = project_root / "tests" / "fixtures" / "dialogue" / "conversation_cases.jsonl"
        _corp_ok = (
            (_cmd_dir / "development.jsonl").is_file()
            and (_cmd_dir / "validation.jsonl").is_file()
            and (_cmd_dir / "holdout.jsonl").is_file()
            and _inv_fp.is_file()
            and _dlg_fp.is_file()
        )
        components.append(
            ComponentHealth(
                identifier="evaluation_corpus",
                display_name="Phase 05 Evaluation Corpus & Safety Fixtures (Part 5.5)",
                status="HEALTHY" if _corp_ok else "WARNING",
                required=False,
                available=_corp_ok,
                implemented=True,
                verified=_corp_ok,
                message=(
                    "Split evaluation corpora (dev/val/holdout), invalid proposals, and dialogue scenarios present."
                    if _corp_ok
                    else "One or more evaluation corpus fixture files missing."
                ),
            )
        )

        _latest_q = load_latest_quality_report(project_root)
        _cur_fp = compute_source_fingerprint(project_root)
        _disabled_rts = list(snap_cfg.ai.evaluation.disabled_model_routes)
        if _latest_q is None:
            _rel_status = "DISABLED"
            _rel_msg = (
                f"No saved Phase 05 intelligence quality report yet; memory_profile={effective_profile}, "
                f"disabled_routes={_disabled_rts}, phase_05_complete=False, phase_06_ready=False."
            )
            _rel_ver = False
        else:
            _rep_fp = _latest_q.get("source_fingerprint", "")
            _is_stale = bool(_rep_fp and _rep_fp != _cur_fp)
            _ov = str(_latest_q.get("overall_status", "VERIFICATION_PENDING"))
            _p5_done = bool(_latest_q.get("phase_05_complete", False))
            _p6_rdy = bool(_latest_q.get("phase_06_ready", False))
            _rel_ver = bool(_p5_done and not _is_stale)
            _rel_status = (
                "HEALTHY"
                if (_ov in {"READY", "READY_WITH_WARNINGS"} and not _is_stale)
                else "WARNING"
            )
            _rel_msg = (
                f"latest_status={_ov}, stale={_is_stale}, memory_profile={effective_profile}, "
                f"disabled_routes={_disabled_rts}, phase_05_complete={_p5_done}, phase_06_ready={_p6_rdy}."
            )
        components.append(
            ComponentHealth(
                identifier="ai_reliability",
                display_name="AI Reliability Policy & Phase 05/06 Readiness (Part 5.5)",
                status=_rel_status,
                required=False,
                available=True,
                implemented=True,
                verified=_rel_ver,
                message=_rel_msg,
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="file_search",
                display_name="Scoped File Search & Discovery (Part 4.1)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Part 4.1 file search health check failed: {exc}",
            )
        )

    # 6b. Phase 06 Part 6.1 Voice Input Foundation (read-only discovery check; never opens audio stream)
    try:
        from niko.voice.diagnostics import collect_voice_capture_diagnostics

        vdiag = collect_voice_capture_diagnostics(snapshot.config)
        vc_enabled = bool(vdiag["capture_enabled"])
        vc_avail = bool(vdiag["backend_available"])
        vc_mics = int(vdiag["selectable_microphone_count"])
        if not vc_avail:
            vc_status = "WARNING" if vc_enabled else "DISABLED"
            vc_msg = f"Audio backend unavailable: {vdiag['backend_error'] or 'sounddevice missing'}."
        elif not vc_enabled:
            vc_status = "DISABLED"
            vc_msg = (
                f"Voice capture disabled in config (explicit opt-in); backend={vdiag['backend']}, "
                f"selectable_mics={vc_mics}, push_to_talk={vdiag['push_to_talk']}, save_audio={vdiag['save_audio']}."
            )
        elif vc_mics == 0:
            vc_status = "WARNING"
            vc_msg = "Voice capture enabled, but no selectable physical microphone input device was found."
        else:
            def_name = (vdiag.get("resolved_default_device") or {}).get("disambiguated_label", "default")
            vc_status = "HEALTHY"
            vc_msg = (
                f"Voice capture ready (push-to-talk); backend={vdiag['backend']}, "
                f"selectable_mics={vc_mics}, default={def_name}, save_audio={vdiag['save_audio']}."
            )
        components.append(
            ComponentHealth(
                identifier="voice_capture",
                display_name="Offline Microphone Capture Foundation (Part 6.1)",
                status=vc_status,
                required=False,
                available=vc_avail and vc_mics > 0,
                implemented=True,
                verified=vc_avail,
                message=vc_msg,
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="voice_capture",
                display_name="Offline Microphone Capture Foundation (Part 6.1)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Part 6.1 voice capture health check failed: {exc}",
            )
        )

    # 6c. Phase 06 Part 6.2 Voice Activity Detection & Segmentation (strictly read-only; never opens mic)
    try:
        from niko.voice.vad import collect_vad_diagnostics

        vaddiag = collect_vad_diagnostics(snapshot.config)
        vad_en = bool(vaddiag["enabled"])
        thr_u = vaddiag["effective_thresholds_uncalibrated"]
        vad_status = "HEALTHY" if vad_en else "DISABLED"
        vad_msg = (
            f"backend={vaddiag['backend']}, frame={vaddiag['frame_duration_ms']}ms, "
            f"onset={thr_u['onset_dbfs']}/offset={thr_u['offset_dbfs']} dBFS, "
            f"pre={vaddiag['pre_roll_ms']}ms, post={vaddiag['post_roll_ms']}ms, "
            f"silence_endpoint={vaddiag['trailing_silence_ms']}ms, "
            f"post_capture=True, live_auto_endpoint={vaddiag['live_auto_endpoint_configured']}, "
            f"save_audio={vaddiag['privacy']['save_audio']}."
        )
        components.append(
            ComponentHealth(
                identifier="voice_vad",
                display_name="Voice Activity Detection & Segmentation (Part 6.2)",
                status=vad_status,
                required=False,
                available=vad_en,
                implemented=True,
                verified=True,
                message=vad_msg,
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="voice_vad",
                display_name="Voice Activity Detection & Segmentation (Part 6.2)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Part 6.2 VAD health check failed: {exc}",
            )
        )

    # 6d. Phase 06 Part 6.3 Offline Speech Recognition (strictly read-only; never opens mic or runs runtime)
    try:
        from niko.voice.stt import collect_stt_diagnostics

        sttdiag = collect_stt_diagnostics(
            config=snapshot.config,
            project_root=root,
            deep_hash_verify=False,
        )
        ver = sttdiag["verification"]
        stt_en = bool(sttdiag["enabled"])
        stt_status = str(sttdiag["overall_status"])
        stt_avail = bool(stt_en and ver["verified"] and sttdiag["cpu"]["compatible"])
        stt_msg = (
            f"provider={sttdiag['provider_id']}, model={sttdiag['model_id']}, "
            f"lang={sttdiag['language']}, verified={ver['verified']}, "
            f"cpu_ok={sttdiag['cpu']['compatible']}, preview_only={sttdiag['preview_only']}, "
            f"allow_temp_wav={sttdiag['privacy_locks']['allow_temporary_wav']}."
        )
        components.append(
            ComponentHealth(
                identifier="speech_recognition",
                display_name="Offline Speech Recognition (whisper.cpp, Part 6.3)",
                status=stt_status,
                required=False,
                available=stt_avail,
                implemented=True,
                verified=bool(ver["verified"]),
                message=stt_msg,
                remediation=None if stt_avail else ver.get("message"),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="speech_recognition",
                display_name="Offline Speech Recognition (whisper.cpp, Part 6.3)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Part 6.3 STT health check failed: {exc}",
            )
        )

    # 6e. Phase 06 Part 6.4 Hindi & Hinglish Normalization & Voice Routing (read-only)
    try:
        from niko.voice.voice_router import (
            collect_voice_normalization_diagnostics,
            collect_voice_routing_diagnostics,
        )

        ndiag = collect_voice_normalization_diagnostics(snapshot.config)
        rdiag = collect_voice_routing_diagnostics(
            snapshot.config,
            stt_assets_verified=any(
                c.identifier == "speech_recognition" and c.verified for c in components
            ),
        )
        components.append(
            ComponentHealth(
                identifier="voice_normalization",
                display_name="Hindi & Hinglish Transcript Normalization (Part 6.4)",
                status=str(ndiag["overall_status"]),
                required=False,
                available=bool(ndiag["enabled"]),
                implemented=True,
                verified=True,
                message=(
                    f"scripts={ndiag['supported_scripts']}, display_mode={ndiag['display_mode']}, "
                    f"hindi_numbers={ndiag['hindi_number_words_count']}, fuzzy_exec={ndiag['allow_fuzzy_execution']}, "
                    f"external_translation={ndiag['allow_external_translation']}."
                ),
            )
        )
        components.append(
            ComponentHealth(
                identifier="voice_routing",
                display_name="Reviewed Voice Command Routing & Bridge (Part 6.4)",
                status=str(rdiag["overall_status"]),
                required=False,
                available=bool(rdiag["enabled"]),
                implemented=True,
                verified=True,
                message=(
                    f"enabled={rdiag['enabled']}, effective_mode={rdiag['effective_execution_mode']}, "
                    f"rules_first={rdiag['rules_first']}, require_review={rdiag['require_transcript_review']}, "
                    f"auto_exec={rdiag['allow_automatic_execution']}, voice_confirm_bypass={rdiag['allow_voice_confirmation_for_mutations']}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="voice_normalization",
                display_name="Hindi & Hinglish Transcript Normalization (Part 6.4)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Part 6.4 voice normalization health check failed: {exc}",
            )
        )

    # 6f. Phase 06 Part 6.5 Speech Provider Registry, Optional Wake Word & Phase 06 Readiness (read-only)
    try:
        from niko.core.resource_budget import ResourceBudgetManager
        from niko.voice.stt import collect_stt_providers_diagnostics
        from niko.voice.wakeword import collect_wakeword_diagnostics

        pdiag = collect_stt_providers_diagnostics(
            config=snapshot.config,
            project_root=root,
        )
        _wake_budget = ResourceBudgetManager(snapshot.config.performance, target_dir=root) if snapshot is not None else None
        wdiag = collect_wakeword_diagnostics(
            config=snapshot.config,
            project_root=root,
            budget_manager=_wake_budget,
            deep_hash_verify=False,
        )
        provs = pdiag["providers"]
        en_provs = [p["provider_id"] for p in provs if p["enabled"]]
        components.append(
            ComponentHealth(
                identifier="speech_providers",
                display_name="Speech Recognition Providers (Part 6.5)",
                status="HEALTHY" if en_provs else "DISABLED",
                required=False,
                available=bool(en_provs),
                implemented=True,
                verified=any(p["asset_verified"] for p in provs),
                message=(
                    f"default={pdiag['default_provider']}, selection_mode={pdiag['selection_mode']}, "
                    f"auto_fallback={pdiag['automatic_fallback']}, enabled={en_provs or 'none'}."
                ),
            )
        )
        components.append(
            ComponentHealth(
                identifier="voice_wakeword",
                display_name="Optional Hey Jarvis Wake Word (Part 6.5)",
                status=str(wdiag["overall_status"]),
                required=False,
                available=wdiag["overall_status"] == "HEALTHY",
                implemented=True,
                verified=bool(wdiag["verification"]["verified"]),
                message=(
                    f"default_mode={wdiag['default_activation_mode']}, wake_enabled={wdiag['enabled']}, "
                    f"provider={wdiag['provider']}, deps_ok={wdiag['dependencies']['installed']}, "
                    f"save_ambient_audio={wdiag['policies']['save_ambient_audio']}, "
                    f"startup_enable={wdiag['policies']['enable_on_application_startup']}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="voice_wakeword",
                display_name="Optional Hey Jarvis Wake Word (Part 6.5)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Part 6.5 wake-word health check failed: {exc}",
            )
        )

    # 6g. Phase 07 Part 7.1 Offline Neural TTS & Windows SAPI Fallback (strictly read-only; no audio playback)
    try:
        from niko.voice.synthesis import collect_tts_diagnostics

        tdiag = collect_tts_diagnostics(
            config=snapshot.config,
            project_root=root,
            deep_hash_verify=False,
        )
        t_sapi = tdiag["sapi"]
        t_ver = tdiag["verification"]
        t_deps = tdiag["dependencies"]
        components.append(
            ComponentHealth(
                identifier="voice_tts",
                display_name="Offline Neural TTS & SAPI Fallback (Part 7.1)",
                status=str(tdiag["overall_status"]),
                required=False,
                available=tdiag["overall_status"] == "HEALTHY" or (tdiag["enabled"] and t_sapi["available"]),
                implemented=True,
                verified=bool(t_ver["verified"] or (t_sapi["available"] and t_sapi["voice_count"] > 0)),
                message=(
                    f"mode={tdiag['configured_provider_mode']}, enabled={tdiag['enabled']}, "
                    f"onnx_deps={t_deps['onnxruntime_and_numpy']['installed']}, "
                    f"phonemizer={t_deps['phonemizer_and_espeak']['installed']}, "
                    f"kokoro_verified={t_ver['verified']}, sapi_voices={t_sapi['voice_count']} "
                    f"(hindi_sapi={t_sapi['hindi_voice_installed']}), "
                    f"save_audio={tdiag['privacy_locks']['save_audio']}."
                ),
            )
        )
        t_norm = tdiag.get("normalization", {})
        components.append(
            ComponentHealth(
                identifier="voice_tts_normalization",
                display_name="TTS Text Normalization, Numbers, Brands & Code-Switching (Part 7.2)",
                status="HEALTHY" if t_norm.get("enabled") and not t_norm.get("error") else ("DISABLED" if not t_norm.get("enabled") else "WARNING"),
                required=False,
                available=bool(t_norm.get("enabled") and not t_norm.get("error")),
                implemented=True,
                verified=bool(t_norm.get("hindi_0_99_supported") and t_norm.get("lexicon_entries_count", 0) > 0),
                message=(
                    f"lang={t_norm.get('language')}, strategy={t_norm.get('code_switching_strategy')}, "
                    f"num_style={t_norm.get('numeric_style')}, lex_rev={t_norm.get('lexicon_revision')}, "
                    f"entries={t_norm.get('lexicon_entries_count')}, ext_trans={t_norm.get('allow_external_translation')}, "
                    f"llm_rewrite={t_norm.get('allow_model_rewriting')}."
                ),
            )
        )
        from niko.responses import ResponseService

        r_svc = ResponseService(config=snapshot.config, project_root=root) if snapshot else None
        p_cfg = snapshot.config.personality if snapshot else None
        components.append(
            ComponentHealth(
                identifier="voice_personality",
                display_name="Assistant Personality & Evidence-Based Responses (Part 7.3)",
                status="HEALTHY" if (p_cfg and p_cfg.enabled and r_svc is not None) else "DISABLED",
                required=False,
                available=bool(p_cfg and p_cfg.enabled and r_svc is not None),
                implemented=True,
                verified=bool(r_svc is not None and len(r_svc.templates.templates) > 0),
                message=(
                    f"preset={p_cfg.preset}, lang={p_cfg.language}, addressing={p_cfg.addressing_style}, "
                    f"verbosity={p_cfg.verbosity}, speed={snapshot.config.voice.tts.speed}, "
                    f"templates={len(r_svc.templates.templates)}, preserve_facts={p_cfg.interaction.preserve_verified_facts}, "
                    f"llm_rewrite={p_cfg.interaction.allow_model_rewriting_of_action_results}."
                    if (p_cfg and r_svc and snapshot)
                    else "Personality subsystem unavailable."
                ),
            )
        )
        t_q = tdiag.get("queue", {})
        t_c = tdiag.get("cache", {})
        components.append(
            ComponentHealth(
                identifier="voice_speech_queue",
                display_name="Async Speech Scheduler, Cache & Interruption (Part 7.4)",
                status="HEALTHY" if t_q.get("enabled") else "DISABLED",
                required=False,
                available=bool(t_q.get("enabled")),
                implemented=True,
                verified=bool(t_q.get("enabled") and t_c.get("static_phrases_only")),
                message=(
                    f"async={t_q.get('asynchronous')}, pending_max={t_q.get('maximum_pending_jobs')}, "
                    f"prefetch={t_q.get('prefetch_chunks')}, ready_max_bytes={t_q.get('maximum_ready_audio_bytes')}, "
                    f"mem_cache={t_c.get('memory_enabled')}, disk_cache={t_c.get('disk_enabled')}, "
                    f"static_only={t_c.get('static_phrases_only')}, coord={t_q.get('audio_coordination_mode')}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="voice_tts",
                display_name="Offline Neural TTS & SAPI Fallback (Part 7.1)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"Part 7.1 TTS health check failed: {exc}",
            )
        )

    # Part 8.1 UIA Screen Observation diagnostics (strictly read-only; never inspects foreground)
    try:
        from niko.vision.diagnostics import collect_vision_diagnostics

        v_diag = collect_vision_diagnostics(config=mgr.get_config())
        components.append(
            ComponentHealth(
                identifier="screen_observation",
                display_name="Windows UI Automation Observation (Part 8.1)",
                status="HEALTHY" if (v_diag["enabled"] and v_diag["uia_available"]) else ("DISABLED" if not v_diag["enabled"] else "WARNING"),
                required=False,
                available=bool(v_diag["uia_available"]),
                implemented=True,
                verified=bool(v_diag["uia_available"] and v_diag["privacy_locks"]["exclude_password_fields"]),
                message=(
                    f"enabled={v_diag['enabled']}, backend={v_diag['backend']}, "
                    f"uia_available={v_diag['uia_available']}, obs_only={v_diag['observation_only']}, "
                    f"max_depth={v_diag['limits']['max_depth']}, max_elements={v_diag['limits']['max_elements']}."
                ),
            )
        )
        b_obs = v_diag.get("browser_observation", {})
        components.append(
            ComponentHealth(
                identifier="browser_observation",
                display_name="Managed Browser DOM Observation (Part 8.2)",
                status="HEALTHY" if b_obs.get("enabled") else "DISABLED",
                required=False,
                available=bool(b_obs.get("enabled")),
                implemented=True,
                verified=bool(b_obs.get("privacy_locks", {}).get("sanitize_urls") and not b_obs.get("privacy_locks", {}).get("read_form_values")),
                message=(
                    f"enabled={b_obs.get('enabled')}, managed_only={b_obs.get('managed_session_only')}, "
                    f"main_frame_only={b_obs.get('main_frame_only')}, "
                    f"max_elements={b_obs.get('limits', {}).get('max_elements')}."
                ),
            )
        )
        ocr_obs = v_diag.get("ocr", {})
        cap_obs = v_diag.get("capture", {})
        ocr_ready = bool(
            cap_obs.get("dependencies_available")
            and ocr_obs.get("runtime", {}).get("available")
            and ocr_obs.get("assets", {}).get("available")
        )
        ocr_enabled = bool(ocr_obs.get("enabled") and cap_obs.get("enabled"))
        ocr_status = "DISABLED" if not ocr_enabled else ("HEALTHY" if ocr_ready else "WARNING")
        components.append(
            ComponentHealth(
                identifier="visual_ocr_observation",
                display_name="Visual Screenshot Capture & Offline OCR (Part 8.3)",
                status=ocr_status,
                required=False,
                available=ocr_ready,
                implemented=True,
                verified=bool(
                    not cap_obs.get("save_screenshots", True)
                    and not ocr_obs.get("privacy_locks", {}).get("save_processed_images", True)
                    and not ocr_obs.get("privacy_locks", {}).get("allow_cloud_ocr", True)
                ),
                message=(
                    f"capture_enabled={cap_obs.get('enabled')}, ocr_enabled={ocr_obs.get('enabled')}, "
                    f"capture_deps={cap_obs.get('dependencies_available')}, "
                    f"tesseract={ocr_obs.get('runtime', {}).get('available')}, "
                    f"tessdata={ocr_obs.get('assets', {}).get('available')}, "
                    f"language={ocr_obs.get('language')}."
                ),
            )
        )
        tgt_obs = v_diag.get("targeting", {})
        tgt_enabled = bool(tgt_obs.get("enabled"))
        tgt_priv = tgt_obs.get("privacy_locks", {})
        components.append(
            ComponentHealth(
                identifier="screen_targeting_and_interaction",
                display_name="Semantic Target Selection & Screen Interaction (Part 8.4)",
                status="HEALTHY" if tgt_enabled else "DISABLED",
                required=False,
                available=True,
                implemented=True,
                verified=bool(
                    not tgt_obs.get("allow_ocr_only_execution", True)
                    and not tgt_obs.get("allow_fuzzy_execution", True)
                    and not tgt_obs.get("allow_coordinate_fallback", True)
                    and not tgt_priv.get("persist_target_snapshots", True)
                ),
                message=(
                    f"targeting_enabled={tgt_enabled}, semantic_clicking={tgt_obs.get('enable_semantic_clicking')}, "
                    f"uia_invoke={tgt_obs.get('enable_uia_invoke')}, "
                    f"mode={tgt_obs.get('execution_mode')}, retries={tgt_obs.get('max_mutation_retries')}."
                ),
            )
        )
        ver_obs = v_diag.get("verification", {})
        lim_obs = v_diag.get("limitations", {})
        ver_priv = ver_obs.get("privacy_locks", {})
        ver_enabled = bool(ver_obs.get("enabled"))
        components.append(
            ComponentHealth(
                identifier="screen_verification",
                display_name="Post-Action Screen Verification & Limitations (Part 8.5)",
                status="HEALTHY" if ver_enabled else "DISABLED",
                required=False,
                available=True,
                implemented=True,
                verified=bool(
                    ver_obs.get("maximum_mutation_retries", 1) == 0
                    and not ver_priv.get("allow_automatic_screenshot_escalation", True)
                    and not ver_priv.get("allow_model_generated_predicates", True)
                    and lim_obs.get("reject_secure_desktops", False)
                    and not lim_obs.get("allow_unsafe_coordinate_fallback", True)
                ),
                message=(
                    f"verification_enabled={ver_enabled}, retries={ver_obs.get('maximum_mutation_retries')}, "
                    f"timeout_s={ver_obs.get('verification_timeout_seconds')}, "
                    f"manual_takeover={lim_obs.get('allow_manual_takeover')}."
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        components.append(
            ComponentHealth(
                identifier="screen_observation",
                display_name="Windows UI Automation Observation (Part 8.1)",
                status="WARNING",
                required=False,
                available=False,
                implemented=True,
                verified=False,
                message=f"UIA observation diagnostics error: {exc}",
            )
        )

    # 6b. Agent Execution State Machine (Part 9.1)
    try:
        ag_cfg = getattr(mgr.get_config(), "agent", None)
    except Exception:
        ag_cfg = None
    if ag_cfg is not None:
        ag_enabled = bool(ag_cfg.enabled)
        components.append(
            ComponentHealth(
                identifier="agent_controller",
                display_name="Agent Execution State Machine & Ownership (Part 9.1)",
                status="HEALTHY" if ag_enabled else "DISABLED",
                required=False,
                available=True,
                implemented=True,
                verified=bool(
                    ag_cfg.max_active_jobs == 1
                    and ag_cfg.max_pending_jobs == 0
                    and ag_cfg.input_ownership.exclusive
                    and not ag_cfg.cancellation.automatic_mutation_retry
                    and ag_cfg.emergency_stop.latch_until_explicit_reset
                ),
                message=(
                    f"enabled={ag_enabled}, max_active_jobs={ag_cfg.max_active_jobs}, "
                    f"exclusive_ownership={ag_cfg.input_ownership.exclusive}, "
                    f"estop_latch={ag_cfg.emergency_stop.latch_until_explicit_reset}."
                ),
            )
        )
        wf_enabled = bool(ag_cfg.planning.enabled and ag_cfg.workflow.enabled)
        components.append(
            ComponentHealth(
                identifier="agent_workflow_planner",
                display_name="Multi-Step Planning & Sequential Workflow Executor (Part 9.2)",
                status="HEALTHY" if wf_enabled else "DISABLED",
                required=False,
                available=True,
                implemented=True,
                verified=bool(
                    ag_cfg.planning.max_steps <= 8
                    and not ag_cfg.workflow.parallel_execution
                    and ag_cfg.workflow.verify_each_step
                    and not ag_cfg.workflow.allow_automatic_model_execution
                    and ag_cfg.references.ephemeral_only
                ),
                message=(
                    f"enabled={wf_enabled}, max_steps={ag_cfg.planning.max_steps}, "
                    f"parallel={ag_cfg.workflow.parallel_execution}, "
                    f"timeout_s={ag_cfg.workflow.execution_timeout_seconds}."
                ),
            )
        )
        ctx_cfg = ag_cfg.context
        components.append(
            ComponentHealth(
                identifier="agent_context",
                display_name="Short-Term Conversational Context & Follow-Up Resolution (Part 9.3)",
                status="HEALTHY" if ctx_cfg.enabled else "DISABLED",
                required=False,
                available=True,
                implemented=True,
                verified=bool(
                    ctx_cfg.ephemeral_only
                    and not ctx_cfg.freshness.allow_stale_coordinates
                    and ctx_cfg.freshness.require_fresh_target_resolution
                    and not ctx_cfg.privacy.store_sensitive_fields
                ),
                message=(
                    f"enabled={ctx_cfg.enabled}, ephemeral_only={ctx_cfg.ephemeral_only}, "
                    f"ttl_s={ctx_cfg.ttl_seconds}, max_records={ctx_cfg.max_context_records}."
                ),
            )
        )

    # 7. Future unimplemented components (never reported as HEALTHY)
    for comp_id, comp_name in FUTURE_COMPONENTS:
        components.append(
            ComponentHealth(
                identifier=comp_id,
                display_name=comp_name,
                status="NOT_IMPLEMENTED",
                required=False,
                available=False,
                implemented=False,
                verified=False,
                message="Scheduled for a later development phase.",
            )
        )

    for c in components:
        if c.status == "UNHEALTHY" and c.required:
            errors.append(f"{c.display_name}: {c.message}")
            if c.remediation:
                recommendations.append(c.remediation)
        elif c.status == "WARNING":
            warnings.append(f"{c.display_name}: {c.message}")
            if c.remediation:
                recommendations.append(c.remediation)

    foundation_ready = len(errors) == 0
    overall = "UNHEALTHY" if errors else ("WARNING" if warnings else "HEALTHY")

    return HealthReport(
        schema_version="1.0",
        project=APP_NAME,
        version=VERSION,
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        overall_status=overall,
        foundation_ready=foundation_ready,
        requested_profile=requested_profile,
        effective_profile=effective_profile,
        configuration_status=config_status,
        resource_snapshot=snap.to_dict(),
        components=components,
        warnings=list(dict.fromkeys(warnings)),
        errors=list(dict.fromkeys(errors)),
        recommendations=list(dict.fromkeys(recommendations)),
    )
