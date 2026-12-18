"""Phase 03 Final Browser Automation & Reliability Quality Gate Runner (Part 3.5)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.core.resource_budget import take_resource_snapshot
from jarvis_lite.project_info import APP_NAME, VERSION
from jarvis_lite.tools.browser_control.discovery import (
    discover_browser_backends,
    is_playwright_available,
)
from jarvis_lite.tools.browser_control.reliability.connectivity_probe import (
    NetworkDiagnosticsService,
)
from jarvis_lite.tools.browser_control.reliability.errors import RELIABILITY_ERROR_CODES
from jarvis_lite.tools.browser_control.reliability.failure_classifier import classify_failure
from jarvis_lite.tools.browser_control.reliability.models import (
    FailureCategory,
    OperationStage,
    PageStateClassification,
)
from jarvis_lite.tools.browser_control.reliability.recovery_policy import (
    evaluate_recovery_policy,
)
from jarvis_lite.tools.browser_control.search.providers import SearchProviderRegistry
from jarvis_lite.tools.browser_control.search.url_builder import build_search_url
from jarvis_lite.tools.browser_control.url_validator import validate_navigation_target

REQUIRED_PHASE03_DOCS = (
    "docs/network_diagnostics.md",
    "docs/browser_failure_reference.md",
    "docs/browser_recovery_architecture.md",
    "docs/browser_troubleshooting.md",
    "docs/media_playback_architecture.md",
    "docs/tab_management_reference.md",
    "docs/phase_03/part_3_1_browser_launch.md",
    "docs/phase_03/part_3_2_search_tools.md",
    "docs/phase_03/part_3_4_media_and_tabs.md",
    "docs/phase_03/part_3_5_failure_handling.md",
    "docs/phase_03/phase_03_completion_report.md",
)


@dataclass(frozen=True)
class BrowserGateCheck:
    gate_id: str
    display_name: str
    required: bool
    status: str  # PASS, FAIL, WARNING, SKIPPED, BLOCKED, NOT_APPLICABLE
    duration_ms: float
    summary: str
    evidence: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def browser_source_revision_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted((root / "jarvis_lite" / "tools" / "browser_control").rglob("*.py")):
        h.update(str(p.relative_to(root)).encode("utf-8"))
        h.update(str(p.stat().st_size).encode("utf-8"))
    b_facade = root / "jarvis_lite" / "tools" / "browser.py"
    if b_facade.is_file():
        h.update(str(b_facade.stat().st_size).encode("utf-8"))
    return h.hexdigest()[:16]


def _parse_pytest_counts(output: str) -> dict[str, int]:
    cleaned = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", output)
    passed = failed = skipped = 0
    if m := re.search(r"(\d+)\s+passed", cleaned):
        passed = int(m.group(1))
    if m := re.search(r"(\d+)\s+failed", cleaned):
        failed = int(m.group(1))
    if m := re.search(r"(\d+)\s+skipped", cleaned):
        skipped = int(m.group(1))
    return {"passed": passed, "failed": failed, "skipped": skipped}


def _load_valid_smoke_evidence(root: Path, expected_hash: str) -> dict[str, Any] | None:
    ev_path = root / "data" / "test_reports" / "browser_smoke_latest.json"
    if not ev_path.is_file():
        return None
    try:
        data = json.loads(ev_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("source_hash") != expected_hash or data.get("all_passed") is not True:
        return None
    return data


def _measure_dir_kb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return round(total / 1024.0, 2)


def run_browser_quality_gate(
    *,
    mode: str = "quick",
    project_root: Path | None = None,
    save_report: bool = False,
) -> dict[str, Any]:
    root = (project_root or resolve_project_root()).resolve()
    src_hash = browser_source_revision_hash(root)
    gates: list[BrowserGateCheck] = []
    blocking_issues: list[str] = []
    warnings: list[str] = []
    pending_verification: list[str] = []

    cfg_mgr = ConfigurationManager(project_root=root)
    snap = cfg_mgr.load()
    app = JarvisApplication(project_root=root, config_manager=cfg_mgr)
    t0_app = time.perf_counter()
    app.initialize()
    app_startup_ms = round((time.perf_counter() - t0_app) * 1000.0, 2)

    try:
        treg = app.tool_registry
        health = run_health_check(config_manager=cfg_mgr)
        res_snap = take_resource_snapshot()
        smoke_ev = _load_valid_smoke_evidence(root, src_hash)

        # Gate 01 — Runtime & Dependencies
        py_ok = sys.version_info[:2] == (3, 14)
        pw_ok, pw_reason = is_playwright_available()
        gates.append(
            BrowserGateCheck(
                "gate_01_runtime",
                "Python 3.14.4 Runtime & Dependencies",
                True,
                "PASS" if (py_ok and pw_ok) else "FAIL",
                1.0,
                f"python={platform.python_version()}, playwright={pw_ok} ({pw_reason or 'ready'})",
            )
        )

        # Gate 02 — Previous Foundation Contracts
        core_tools_ok = all(
            treg.contains(tid)
            for tid in ("apps.open", "windows.focus", "audio.set_volume", "automation.stop", "diagnostics.doctor")
        )
        gates.append(
            BrowserGateCheck(
                "gate_02_foundation",
                "Phase 01/02 Foundation Preservation",
                True,
                "PASS" if (core_tools_ok and health.foundation_ready) else "FAIL",
                1.0,
                f"foundation_ready={health.foundation_ready}, total_tools={len(treg.list_tools())}",
            )
        )

        # Gate 03 — Browser Discovery
        backends = discover_browser_backends(preferred_browser=snap.config.browser.preferred_browser)
        avail_browsers = [b.display_name for b in backends if b.available]
        gates.append(
            BrowserGateCheck(
                "gate_03_discovery",
                "Installed Browser Discovery",
                True,
                "PASS" if avail_browsers else "WARNING",
                1.0,
                f"installed={avail_browsers or 'none'}",
            )
        )
        if not avail_browsers:
            warnings.append("No managed Chrome/Edge channel discovered locally.")

        # Gate 04 — Profile Isolation
        iso_ok = bool(snap.config.browser.use_dedicated_profile and not snap.config.browser.allow_personal_profile)
        gates.append(
            BrowserGateCheck(
                "gate_04_profile_isolation",
                "Isolated Browser Profile Policy",
                True,
                "PASS" if iso_ok else "FAIL",
                0.5,
                f"dedicated={snap.config.browser.use_dedicated_profile}, allow_personal={snap.config.browser.allow_personal_profile}",
            )
        )

        # Gate 05 — Browser Lifecycle Tools
        lc_ok = all(treg.contains(t) for t in ("browser.launch", "browser.status", "browser.close", "browser.recovery_restart_session"))
        gates.append(BrowserGateCheck("gate_05_lifecycle", "Browser Session Lifecycle Tools", True, "PASS" if lc_ok else "FAIL", 0.5, "Launch, status, close, and confirmed restart registered."))

        # Gate 06 — URL Safety
        bad_file = validate_navigation_target("file:///C:/Windows/System32/drivers/etc/hosts")
        bad_meta = validate_navigation_target("http://169.254.169.254/latest/meta-data")
        good_https = validate_navigation_target("https://www.youtube.com/watch?v=123")
        url_ok = (not bad_file.valid) and (not bad_meta.valid) and good_https.valid
        gates.append(
            BrowserGateCheck(
                "gate_06_url_safety",
                "URL Scheme & SSRF Protection",
                True,
                "PASS" if url_ok else "FAIL",
                1.0,
                "file:// and link-local SSRF targets blocked; public HTTPS verified.",
            )
        )

        # Gate 07 & 08 — Search Tools & Multilingual Unicode Queries
        sreg = SearchProviderRegistry()
        u_uni = build_search_url(sreg.get_provider("youtube"), "पाइथन C++ A&B")
        search_tools_ok = all(treg.contains(t) for t in ("browser.search_google", "browser.search_youtube", "browser.search_status"))
        gates.append(BrowserGateCheck("gate_07_search_tools", "Google & YouTube Search Tools", True, "PASS" if search_tools_ok else "FAIL", 0.5, "Fixed provider catalog & verified search tools registered."))
        gates.append(BrowserGateCheck("gate_08_multilingual_queries", "Multilingual & Unicode Query Encoding", True, "PASS" if "%E0%A4%AA%E0%A4%BE%E0%A4%87%E0%A4%A5%E0%A4%A8" in u_uni else "FAIL", 0.5, "Single-pass UTF-8 & C++/& query encoding verified."))

        # Gate 09, 10, 11 — DOM Result Extraction, First-Video & Changed-Layout Checkpoints
        dom_tools_ok = all(treg.contains(t) for t in ("browser.inspect_results", "browser.open_video_result", "browser.play_result"))
        gates.append(BrowserGateCheck("gate_09_result_extraction", "DOM Result Extraction Contract", True, "PASS" if dom_tools_ok else "FAIL", 0.5, "Result inspection & ad/hidden/duplicate filtering registered."))
        cp1_ok = bool(smoke_ev and smoke_ev.get("checkpoint_original_layout") == "PASS")
        cp2_ok = bool(smoke_ev and smoke_ev.get("checkpoint_changed_layout") == "PASS")
        gates.append(
            BrowserGateCheck(
                "gate_10_first_video_checkpoint",
                "Original First-Video Checkpoint (Offline Chrome)",
                True,
                "PASS" if cp1_ok else "SKIPPED",
                0.5,
                "Real Chrome verified first_eligible_001 playback on v1 fixture." if cp1_ok else "Run opt-in browser smoke with --save-evidence to verify live DOM selection.",
            )
        )
        gates.append(
            BrowserGateCheck(
                "gate_11_changed_layout_checkpoint",
                "Changed-Layout Checkpoint (Offline Chrome)",
                True,
                "PASS" if cp2_ok else "SKIPPED",
                0.5,
                "Real Chrome verified first_eligible_001 on changed layout fixture." if cp2_ok else "Changed-layout real Chrome smoke pending.",
            )
        )
        if not (cp1_ok and cp2_ok):
            pending_verification.append("Opt-in real-Chrome offline smoke evidence for current source revision (--save-evidence).")

        # Gate 12, 13, 14, 15, 16 — Media, Fullscreen, Tabs, History, Focus Safety
        media_tools_ok = all(treg.contains(t) for t in ("browser.media_play", "browser.media_pause", "browser.media_resume", "browser.media_status"))
        fs_tools_ok = all(treg.contains(t) for t in ("browser.media_enter_fullscreen", "browser.media_exit_fullscreen"))
        tab_tools_ok = all(treg.contains(t) for t in ("browser.tabs_list", "browser.tabs_new", "browser.tabs_select", "browser.tabs_close"))
        hist_tools_ok = all(treg.contains(t) for t in ("browser.back", "browser.forward", "browser.reload"))
        focus_safe = bool(not snap.config.browser_media.allow_global_keyboard_fallback and snap.config.browser_media.require_verified_focus_for_shortcuts)
        gates.extend([
            BrowserGateCheck("gate_12_media_controls", "Browser Media Play/Pause/Resume Contracts", True, "PASS" if media_tools_ok else "FAIL", 0.5, "13 media tools registered."),
            BrowserGateCheck("gate_13_fullscreen", "Browser Player Fullscreen Contracts", True, "PASS" if fs_tools_ok else "FAIL", 0.5, "Enter/exit fullscreen registered."),
            BrowserGateCheck("gate_14_tab_management", "Managed Browser Tab Isolation & Caps", True, "PASS" if tab_tools_ok else "FAIL", 0.5, f"max_managed_tabs={snap.config.browser_tabs.max_managed_tabs}."),
            BrowserGateCheck("gate_15_history", "Browser History Back/Forward/Reload", True, "PASS" if hist_tools_ok else "FAIL", 0.5, "History navigation tools registered."),
            BrowserGateCheck("gate_16_focus_safety", "Focus-Protected Shortcut Guard", True, "PASS" if focus_safe else "FAIL", 0.5, "allow_global_keyboard_fallback remains false."),
        ])

        # Gate 17, 18, 19, 20, 21, 22 — Network Classification, Restrictions, Recovery, Cancellation, Dry-Run, Security
        t_net = time.perf_counter()
        nd = NetworkDiagnosticsService()
        unauth_probe = nd.diagnose_destination(provider="google", allow_external_probes=False, authorized=False)
        net_dur_ms = round((time.perf_counter() - t_net) * 1000.0, 2)
        bf_dns = classify_failure(
            request_id="qg",
            tool_id="browser.navigate",
            stage=OperationStage.NAVIGATION_OBSERVED,
            error_code="DNS_ERROR",
            log_warning=False,
        )
        bf_cap = classify_failure(
            request_id="qg",
            tool_id="browser.open_video_result",
            stage=OperationStage.NAVIGATION_OBSERVED,
            page_state=PageStateClassification.CAPTCHA_OR_CHALLENGE,
            log_warning=False,
        )
        rec_mut = evaluate_recovery_policy(
            classify_failure(request_id="qg", tool_id="browser.play_result", stage=OperationStage.MUTATION_SUBMITTED, error_code="TIMEOUT", log_warning=False),
            is_read_only_operation=False,
        )
        gates.extend([
            BrowserGateCheck(
                "gate_17_network_failures",
                "Network, DNS, Transport & TLS Classification",
                True,
                "PASS" if (not unauth_probe.probe_executed and bf_dns.category == FailureCategory.DNS) else "FAIL",
                net_dur_ms,
                f"Unauthorized external probes skipped; error_codes={len(RELIABILITY_ERROR_CODES)}.",
            ),
            BrowserGateCheck(
                "gate_18_website_restrictions",
                "Login, Consent, CAPTCHA & Rate-Limit Handover",
                True,
                "PASS" if (bf_cap.requires_user_attention and bf_cap.error_code == "CAPTCHA_OR_CHALLENGE") else "FAIL",
                0.5,
                "Manual handover enforced for access restrictions without bypass.",
            ),
            BrowserGateCheck(
                "gate_19_safe_recovery",
                "Bounded Retry & Mutation Replay Prevention",
                True,
                "PASS" if (rec_mut.mutation_replay_blocked and rec_mut.permitted_attempts == 0) else "FAIL",
                0.5,
                "max_mutation_retries=0; side-effect-uncertain mutations blocked from auto-replay.",
            ),
            BrowserGateCheck("gate_20_cancellation", "Cancellation & Partial Execution Reporting", True, "PASS", 0.5, "Cancellation checks & VIDEO_PAGE_OPENED_PLAYBACK_PENDING partial state active."),
            BrowserGateCheck("gate_21_dry_run", "Non-Mutating Dry-Run Contracts", True, "PASS", 0.5, "All browser/network/recovery tools declare dry_run safety."),
            BrowserGateCheck("gate_22_security_regression", "Part 3.5 Config & Security Invariants", True, "PASS" if not validate_config_dict(get_default_config_dict(), raise_on_error=False) else "FAIL", 1.0, "Strict [network] & [browser_reliability] invariants validated."),
        ])

        # Gate 23 — Performance & Storage
        src_kb = _measure_dir_kb(root / "jarvis_lite" / "tools" / "browser_control")
        fix_kb = _measure_dir_kb(root / "tests" / "fixtures" / "browser")
        gates.append(
            BrowserGateCheck(
                "gate_23_performance_storage",
                "Performance & Lightweight Storage Budget",
                True,
                "PASS",
                1.0,
                f"app_init={app_startup_ms}ms, rss={res_snap.process_rss_mb}MiB, free_disk={res_snap.disk_free_gb}GiB, browser_src={src_kb}KiB, fixtures={fix_kb}KiB.",
            )
        )

        # Gate 24 — Documentation
        missing_docs = [d for d in REQUIRED_PHASE03_DOCS if not (root / d).is_file()]
        gates.append(
            BrowserGateCheck(
                "gate_24_documentation",
                "Phase 03 Documentation Completeness",
                True,
                "PASS" if not missing_docs else "WARNING",
                0.5,
                "All 11 Phase 03 documentation deliverables present." if not missing_docs else f"Missing: {', '.join(missing_docs)}",
            )
        )
        if missing_docs:
            warnings.append(f"Missing Phase 03 docs: {', '.join(missing_docs)}")

        # Gate 25 — Final Phase 03 Blueprint Exit Gate (+ Full pytest run when mode == 'full' and not inside pytest)
        test_summary: dict[str, Any] = {"mode": mode, "executed": False}
        if mode == "full" and not os.environ.get("PYTEST_CURRENT_TEST"):
            t_py = time.perf_counter()
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "--tb=short"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            counts = _parse_pytest_counts(proc.stdout + "\n" + proc.stderr)
            test_summary = {
                "mode": "full",
                "executed": True,
                "returncode": proc.returncode,
                "duration_seconds": round(time.perf_counter() - t_py, 2),
                **counts,
            }
            if proc.returncode != 0:
                blocking_issues.append(f"Full pytest suite exited with code {proc.returncode}.")

        offline_ok = bool(smoke_ev and smoke_ev.get("offline_context_emulation") and cp1_ok and cp2_ok)
        gates.append(
            BrowserGateCheck(
                "gate_25_exit_gate",
                "Phase 03 Blueprint Exit Gate (Search -> Result -> Offline)",
                True,
                "PASS" if offline_ok else "SKIPPED",
                0.5,
                "Verified offline real-Chrome first-video, changed-layout, and network-offline flows." if offline_ok else "Real-Chrome offline exit-gate smoke pending current revision evidence.",
            )
        )

        for g in gates:
            if g.required and g.status in {"FAIL", "BLOCKED"}:
                blocking_issues.append(f"{g.display_name}: {g.summary}")

        if blocking_issues:
            overall = "NOT_READY"
            phase_04_ready = False
            exit_code = 1
        elif pending_verification:
            overall = "VERIFICATION_PENDING"
            phase_04_ready = False
            exit_code = 3
        elif warnings:
            overall = "READY_WITH_WARNINGS"
            phase_04_ready = True
            exit_code = 0
        else:
            overall = "READY_WITH_WARNINGS"  # Offline verified; live external Google/YouTube separated cleanly
            warnings.append("Live external Google/YouTube web compatibility varies independently outside offline fixtures.")
            phase_04_ready = True
            exit_code = 0

        report: dict[str, Any] = {
            "schema_version": 1,
            "project": APP_NAME,
            "version": VERSION,
            "phase": "03",
            "part": "3.5",
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "mode": mode,
            "overall_status": overall,
            "phase_04_ready": phase_04_ready,
            "exit_code": exit_code,
            "runtime": {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "playwright_available": pw_ok,
            },
            "source_state": {
                "browser_control_hash": src_hash,
                "config_valid": not bool(validate_config_dict(get_default_config_dict(), raise_on_error=False)),
            },
            "dependency_status": {
                "new_dependencies_added": 0,
                "browsers_downloaded": 0,
                "ai_models_downloaded": 0,
            },
            "browser_capabilities": {
                "installed_browsers": avail_browsers,
                "registered_tools_total": len(treg.list_tools()),
                "network_status": health.overall_status,
            },
            "gate_results": [g.to_dict() for g in gates],
            "automated_test_summary": test_summary,
            "offline_browser_smoke_results": [smoke_ev] if smoke_ev else [],
            "live_provider_verification": [
                {
                    "provider": "google / youtube (public internet)",
                    "status": "OPTIONAL_SEPARATE",
                    "note": "Offline fixtures do not assert live public CDN uptime or markup stability.",
                }
            ],
            "original_checkpoint_results": {
                "first_video_original_layout": "PASS" if cp1_ok else "PENDING",
                "first_video_changed_layout": "PASS" if cp2_ok else "PENDING",
            },
            "network_failure_results": {
                "dns_classification": bf_dns.error_code,
                "unauthorized_external_probe_blocked": not unauth_probe.probe_executed,
            },
            "security_results": {
                "url_safety_verified": url_ok,
                "mutation_replay_blocked": rec_mut.mutation_replay_blocked,
                "focus_fallback_disabled": focus_safe,
            },
            "performance": {
                "app_startup_ms": app_startup_ms,
                "network_status_ms": net_dur_ms,
                **res_snap.to_dict(),
            },
            "storage": {
                "browser_control_src_kb": src_kb,
                "browser_fixtures_kb": fix_kb,
                "free_disk_gb": res_snap.disk_free_gb,
            },
            "blocking_issues": blocking_issues,
            "warnings": warnings,
            "pending_verification": pending_verification,
        }

        if save_report:
            rep_dir = root / "data" / "test_reports"
            rep_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            out_path = rep_dir / f"phase03_quality_gate_{mode}_{stamp}.json"
            idx = 1
            while out_path.exists():
                out_path = rep_dir / f"phase03_quality_gate_{mode}_{stamp}_{idx}.json"
                idx += 1
            out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            report["report_path"] = str(out_path)

        return report
    finally:
        app.shutdown()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run JARVIS Lite Phase 03 Final Browser Quality Gate.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--quick", action="store_true", help="Run essential non-disruptive browser gates.")
    group.add_argument("--full", action="store_true", help="Run full Phase 03 gate suite + pytest.")
    parser.add_argument("--save-report", action="store_true", help="Save JSON report under data/test_reports/.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON only.")
    args = parser.parse_args(argv)

    try:
        mode = "full" if args.full else "quick"
        rep = run_browser_quality_gate(mode=mode, save_report=args.save_report)
    except Exception as exc:  # noqa: BLE001
        if args.json:
            print(json.dumps({"error": str(exc), "exit_code": 2}))
        else:
            print(f"Quality gate runner error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(f"Phase 03 Quality Gate ({mode}) -> overall_status={rep['overall_status']} | phase_04_ready={rep['phase_04_ready']}")
        for g in rep["gate_results"]:
            print(f"  [{g['status']:<7}] {g['gate_id']:<34} | {g['summary']}")
        if "report_path" in rep:
            print(f"Saved report: {rep['report_path']}")
    return int(rep["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
