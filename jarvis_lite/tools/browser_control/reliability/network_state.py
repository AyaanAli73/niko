"""Privacy-preserving local network interface observation using psutil (no PII/IP/MAC logging)."""

from __future__ import annotations

import ipaddress
import socket
from datetime import datetime, timezone
from typing import Any

import psutil

from jarvis_lite.tools.browser_control.reliability.models import (
    ConnectivityClassification,
    NetworkObservation,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def inspect_local_interfaces(
    *,
    stats_fn: Any = None,
    addrs_fn: Any = None,
) -> NetworkObservation:
    """Inspect operational Windows interfaces without recording IPs, MACs, or SSIDs."""
    get_stats = stats_fn or psutil.net_if_stats
    get_addrs = addrs_fn or psutil.net_if_addrs
    now = _utc_now_iso()

    try:
        stats = get_stats() or {}
        addrs = get_addrs() or {}
    except (psutil.Error, OSError) as exc:
        return NetworkObservation(
            observed_at=now,
            interface_availability="UNAVAILABLE",
            active_interface_count=0,
            has_non_loopback=False,
            loopback_only=False,
            local_network_state="UNKNOWN",
            destination_host=None,
            dns_state="NOT_TESTED",
            transport_state="NOT_TESTED",
            tls_state="NOT_TESTED",
            http_state="NOT_TESTED",
            connectivity_classification=ConnectivityClassification.UNKNOWN,
            confidence="LOW",
            evidence=(f"Local interface inspection unavailable: {type(exc).__name__}",),
            warnings=("Could not inspect OS network interfaces; internet state remains unconfirmed.",),
            scope="local_only",
            probe_executed=False,
        )

    up_ifaces = [name for name, st in stats.items() if getattr(st, "isup", False)]
    non_loopback_count = 0
    loopback_count = 0

    for if_name in up_ifaces:
        if_has_non_loop = False
        if_has_loop = False
        for snic in addrs.get(if_name, ()):
            fam = getattr(snic, "family", None)
            if fam not in {socket.AF_INET, socket.AF_INET6}:
                continue
            raw_addr = str(getattr(snic, "address", "") or "").split("%", 1)[0].strip()
            if not raw_addr:
                continue
            try:
                ip_obj = ipaddress.ip_address(raw_addr)
            except ValueError:
                continue
            if ip_obj.is_loopback:
                if_has_loop = True
            elif not ip_obj.is_unspecified:
                if_has_non_loop = True
        if if_has_non_loop:
            non_loopback_count += 1
        elif if_has_loop:
            loopback_count += 1

    if not up_ifaces or (non_loopback_count == 0 and loopback_count == 0):
        return NetworkObservation(
            observed_at=now,
            interface_availability="NONE_UP",
            active_interface_count=0,
            has_non_loopback=False,
            loopback_only=False,
            local_network_state="NO_ACTIVE_INTERFACE",
            destination_host=None,
            dns_state="NOT_TESTED",
            transport_state="NOT_TESTED",
            tls_state="NOT_TESTED",
            http_state="NOT_TESTED",
            connectivity_classification=ConnectivityClassification.NO_ACTIVE_INTERFACE,
            confidence="HIGH",
            evidence=("0 operational IP network interfaces reported by OS.",),
            warnings=("No active network interface detected; online websites are unlikely to be reachable.",),
            scope="local_only",
            probe_executed=False,
        )

    if non_loopback_count == 0 and loopback_count > 0:
        return NetworkObservation(
            observed_at=now,
            interface_availability="LOOPBACK_ONLY",
            active_interface_count=loopback_count,
            has_non_loopback=False,
            loopback_only=True,
            local_network_state="LOOPBACK_ONLY",
            destination_host=None,
            dns_state="NOT_TESTED",
            transport_state="NOT_TESTED",
            tls_state="NOT_TESTED",
            http_state="NOT_TESTED",
            connectivity_classification=ConnectivityClassification.NO_ACTIVE_INTERFACE,
            confidence="HIGH",
            evidence=(f"{loopback_count} loopback-only interface(s) active; 0 external interfaces.",),
            warnings=("Only loopback interface is active; external internet is unavailable.",),
            scope="local_only",
            probe_executed=False,
        )

    return NetworkObservation(
        observed_at=now,
        interface_availability="UP",
        active_interface_count=non_loopback_count,
        has_non_loopback=True,
        loopback_only=False,
        local_network_state="LOCAL_INTERFACE_UP",
        destination_host=None,
        dns_state="NOT_TESTED",
        transport_state="NOT_TESTED",
        tls_state="NOT_TESTED",
        http_state="NOT_TESTED",
        connectivity_classification=ConnectivityClassification.LOCAL_NETWORK_AVAILABLE,
        confidence="MEDIUM",
        evidence=(f"{non_loopback_count} non-loopback network interface(s) reported up.",),
        warnings=("An active local interface does not independently prove external internet reachability.",),
        scope="local_only",
        probe_executed=False,
    )
