"""Read-only network diagnostics and capability inspector CLI (Phase 03, Part 3.5)."""

from __future__ import annotations

import argparse
import json
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser_control.reliability.connectivity_probe import (
    NetworkDiagnosticsService,
)
from jarvis_lite.tools.browser_control.reliability.network_state import inspect_local_interfaces


def collect_network_report(*, authorize_probe: bool = False, provider: str | None = None) -> dict[str, Any]:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    cfg = mgr.load().config
    local_obs = inspect_local_interfaces()
    svc = NetworkDiagnosticsService()
    probe_obs = None
    if authorize_probe and provider:
        probe_obs = svc.diagnose_destination(
            provider=provider,
            allow_external_probes=cfg.network.allow_external_probes,
            authorized=True,
            cache_seconds=cfg.network.observation_cache_seconds,
            timeout_seconds=float(cfg.network.probe_timeout_seconds),
            max_deadline_seconds=float(cfg.network.max_probe_deadline_seconds),
        )
    return {
        "schema_version": "1.0",
        "part": "Phase 03, Part 3.5 — Network Diagnostics",
        "local_observation": local_obs.to_dict(),
        "probe_observation": probe_obs.to_dict() if probe_obs else None,
        "policies": {
            "diagnostics_enabled": cfg.network.diagnostics_enabled,
            "allow_external_probes": cfg.network.allow_external_probes,
            "continuous_monitoring": cfg.network.continuous_monitoring,
            "observation_cache_seconds": cfg.network.observation_cache_seconds,
            "probe_timeout_seconds": cfg.network.probe_timeout_seconds,
            "max_probe_deadline_seconds": cfg.network.max_probe_deadline_seconds,
            "log_network_identifiers": cfg.network.log_network_identifiers,
        },
        "capabilities": {
            "interface_inspection": True,
            "passive_browser_reachability": True,
            "approved_provider_probe": True,
            "arbitrary_host_port_scan": False,
            "mac_ip_ssid_collection": False,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect JARVIS Lite local network state and policies.")
    parser.add_argument("--status", action="store_true", help="Show local interface observation (default).")
    parser.add_argument("--policies", action="store_true", help="Show configured [network] policies.")
    parser.add_argument("--capabilities", action="store_true", help="Show diagnostic capability boundaries.")
    parser.add_argument("--authorize-probe", action="store_true", help="Explicitly authorize approved provider probe.")
    parser.add_argument("--provider", choices=("google", "youtube"), help="Approved provider for authorized probe.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    rep = collect_network_report(authorize_probe=args.authorize_probe, provider=args.provider)
    if args.json:
        print(json.dumps(rep, indent=2))
        return 0
    obs = rep["local_observation"]
    print("JARVIS Lite — Network Diagnostics (Part 3.5)")
    print(f"Interface Availability : {obs['interface_availability']} (active={obs['active_interface_count']}, non_loopback={obs['has_non_loopback']})")
    print(f"Classification         : {obs['connectivity_classification']} (confidence={obs['confidence']})")
    if args.policies or not (args.status or args.capabilities):
        print(f"Policies               : {rep['policies']}")
    if args.capabilities:
        print(f"Capabilities           : {rep['capabilities']}")
    if rep["probe_observation"] is not None:
        print(f"Authorized Probe       : {rep['probe_observation']['connectivity_classification']} ({rep['probe_observation']['evidence'][-1]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
