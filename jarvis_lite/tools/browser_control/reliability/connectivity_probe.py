"""On-demand connectivity diagnostics with explicit authorization, monotonic deadlines, and 30s session cache."""

from __future__ import annotations

import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.tools.browser_control.reliability.models import (
    ConnectivityClassification,
    NetworkObservation,
)
from jarvis_lite.tools.browser_control.reliability.network_state import inspect_local_interfaces


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_cancelled(token: Any) -> bool:
    if token is None:
        return False
    if hasattr(token, "is_cancelled"):
        return bool(token.is_cancelled())
    if hasattr(token, "is_set"):
        return bool(token.is_set())
    return False


class NetworkDiagnosticsService:
    """Read-only local status + explicitly authorized bounded approved-provider connectivity probes."""

    def __init__(
        self,
        *,
        provider_registry: Any = None,
        interface_inspector: Any = None,
        clock_fn: Any = None,
    ) -> None:
        if provider_registry is None:
            from jarvis_lite.tools.browser_control.search.providers import SearchProviderRegistry

            provider_registry = SearchProviderRegistry()
        self._providers = provider_registry
        self._inspect_interfaces = interface_inspector or inspect_local_interfaces
        self._clock = clock_fn or time.monotonic
        self._lock = threading.RLock()
        self._cached_probes: dict[str, tuple[float, NetworkObservation]] = {}
        self._passive_outcomes: dict[str, tuple[float, bool, str]] = {}

    def record_passive_outcome(self, host: str | None, *, reachable: bool, summary: str) -> None:
        if not host:
            return
        with self._lock:
            self._passive_outcomes[host.lower()] = (self._clock(), reachable, summary)

    def get_local_status(self, *, destination_host: str | None = None) -> NetworkObservation:
        """Inspect local interfaces + recent passive browser evidence without contacting external hosts."""
        local_obs = self._inspect_interfaces()
        if not destination_host:
            return local_obs
        host_low = destination_host.lower()
        with self._lock:
            passive = self._passive_outcomes.get(host_low)
        if passive is not None:
            ts, ok, summary = passive
            age_s = max(0.0, self._clock() - ts)
            if ok:
                return NetworkObservation(
                    observed_at=_utc_now_iso(),
                    interface_availability=local_obs.interface_availability,
                    active_interface_count=local_obs.active_interface_count,
                    has_non_loopback=local_obs.has_non_loopback,
                    loopback_only=local_obs.loopback_only,
                    local_network_state=local_obs.local_network_state,
                    destination_host=host_low,
                    dns_state="PASSIVE_OBSERVED",
                    transport_state="PASSIVE_OBSERVED",
                    tls_state="PASSIVE_OBSERVED",
                    http_state="REACHABLE_RECENTLY",
                    connectivity_classification=ConnectivityClassification.INTERNET_REACHABLE_FOR_TESTED_DESTINATION,
                    confidence="MEDIUM",
                    evidence=local_obs.evidence + (f"Recent passive browser navigation succeeded for {host_low} ({age_s:.0f}s ago): {summary}",),
                    scope="passive_browser",
                    probe_executed=False,
                    cached=True,
                )
        return local_obs

    def clear_cache(self) -> None:
        with self._lock:
            self._cached_probes.clear()
            self._passive_outcomes.clear()

    def diagnose_destination(
        self,
        *,
        provider: str | None = None,
        allow_external_probes: bool = False,
        authorized: bool = False,
        cache_seconds: int = 30,
        timeout_seconds: float = 5.0,
        max_deadline_seconds: float = 10.0,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> NetworkObservation:
        """Run a bounded read-only probe strictly for an approved provider when explicitly authorized."""
        local_obs = self._inspect_interfaces()
        prov_id = (provider or "google").strip().lower()
        try:
            prov = self._providers.get_provider(prov_id)
        except Exception:  # noqa: BLE001
            return NetworkObservation(
                observed_at=_utc_now_iso(),
                interface_availability=local_obs.interface_availability,
                active_interface_count=local_obs.active_interface_count,
                has_non_loopback=local_obs.has_non_loopback,
                loopback_only=local_obs.loopback_only,
                local_network_state=local_obs.local_network_state,
                destination_host=None,
                dns_state="NOT_TESTED",
                transport_state="NOT_TESTED",
                tls_state="NOT_TESTED",
                http_state="NOT_TESTED",
                connectivity_classification=ConnectivityClassification.UNKNOWN,
                confidence="HIGH",
                evidence=(f"Provider '{prov_id}' is not in approved search provider registry.",),
                scope="local_only",
                probe_executed=False,
                error_code="INVALID_ARGUMENT",
            )
        host = prov.canonical_host
        if not allow_external_probes or not authorized:
            return NetworkObservation(
                observed_at=_utc_now_iso(),
                interface_availability=local_obs.interface_availability,
                active_interface_count=local_obs.active_interface_count,
                has_non_loopback=local_obs.has_non_loopback,
                loopback_only=local_obs.loopback_only,
                local_network_state=local_obs.local_network_state,
                destination_host=host,
                dns_state="NOT_TESTED",
                transport_state="NOT_TESTED",
                tls_state="NOT_TESTED",
                http_state="NOT_TESTED",
                connectivity_classification=local_obs.connectivity_classification,
                confidence="MEDIUM",
                evidence=local_obs.evidence
                + ("External diagnostic probe skipped because explicit authorization/policy was not granted.",),
                scope="local_only",
                probe_executed=False,
                error_code="PERMISSION_DENIED" if (allow_external_probes and not authorized) else None,
            )

        if _is_cancelled(cancellation_token):
            return NetworkObservation(
                observed_at=_utc_now_iso(),
                interface_availability=local_obs.interface_availability,
                active_interface_count=local_obs.active_interface_count,
                has_non_loopback=local_obs.has_non_loopback,
                loopback_only=local_obs.loopback_only,
                local_network_state=local_obs.local_network_state,
                destination_host=host,
                dns_state="CANCELLED",
                transport_state="CANCELLED",
                tls_state="CANCELLED",
                http_state="CANCELLED",
                connectivity_classification=ConnectivityClassification.UNKNOWN,
                confidence="HIGH",
                evidence=("Connectivity probe cancelled before execution.",),
                scope="local_only",
                probe_executed=False,
                error_code="CANCELLED",
            )

        if dry_run:
            return NetworkObservation(
                observed_at=_utc_now_iso(),
                interface_availability=local_obs.interface_availability,
                active_interface_count=local_obs.active_interface_count,
                has_non_loopback=local_obs.has_non_loopback,
                loopback_only=local_obs.loopback_only,
                local_network_state=local_obs.local_network_state,
                destination_host=host,
                dns_state="DRY_RUN",
                transport_state="DRY_RUN",
                tls_state="DRY_RUN",
                http_state="DRY_RUN",
                connectivity_classification=local_obs.connectivity_classification,
                confidence="MEDIUM",
                evidence=local_obs.evidence + (f"Dry-run: would run bounded TLS HEAD check against '{host}'.",),
                scope="local_only",
                probe_executed=False,
            )

        # Serve short-lived cached probe only within configured observation_cache_seconds
        now_m = self._clock()
        if cache_seconds > 0:
            with self._lock:
                cached = self._cached_probes.get(host)
                if cached is not None and (now_m - cached[0]) <= float(cache_seconds):
                    obs_c = cached[1]
                    return NetworkObservation(
                        observed_at=obs_c.observed_at,
                        interface_availability=obs_c.interface_availability,
                        active_interface_count=obs_c.active_interface_count,
                        has_non_loopback=obs_c.has_non_loopback,
                        loopback_only=obs_c.loopback_only,
                        local_network_state=obs_c.local_network_state,
                        destination_host=obs_c.destination_host,
                        dns_state=obs_c.dns_state,
                        transport_state=obs_c.transport_state,
                        tls_state=obs_c.tls_state,
                        http_state=obs_c.http_state,
                        connectivity_classification=obs_c.connectivity_classification,
                        confidence=obs_c.confidence,
                        evidence=obs_c.evidence,
                        warnings=obs_c.warnings,
                        scope=obs_c.scope,
                        probe_executed=False,
                        cached=True,
                        error_code=obs_c.error_code,
                    )

        if not local_obs.has_non_loopback:
            return NetworkObservation(
                observed_at=_utc_now_iso(),
                interface_availability=local_obs.interface_availability,
                active_interface_count=local_obs.active_interface_count,
                has_non_loopback=False,
                loopback_only=local_obs.loopback_only,
                local_network_state=local_obs.local_network_state,
                destination_host=host,
                dns_state="SKIPPED_OFFLINE",
                transport_state="SKIPPED_OFFLINE",
                tls_state="SKIPPED_OFFLINE",
                http_state="SKIPPED_OFFLINE",
                connectivity_classification=ConnectivityClassification.NO_ACTIVE_INTERFACE,
                confidence="HIGH",
                evidence=local_obs.evidence,
                scope="local_only",
                probe_executed=False,
                error_code="INTERNET_UNAVAILABLE_LIKELY",
            )

        deadline = now_m + max(1.0, min(float(timeout_seconds), float(max_deadline_seconds)))
        obs = self._execute_bounded_probe(host=host, local_obs=local_obs, deadline=deadline, cancellation_token=cancellation_token)
        if cache_seconds > 0 and obs.error_code != "CANCELLED":
            with self._lock:
                self._cached_probes[host] = (self._clock(), obs)
        return obs

    def _execute_bounded_probe(
        self,
        *,
        host: str,
        local_obs: NetworkObservation,
        deadline: float,
        cancellation_token: Any,
    ) -> NetworkObservation:
        def _remaining() -> float:
            return max(0.2, deadline - self._clock())

        # Step 1: Bounded DNS via tiny non-blocking waiter (Windows OS getaddrinfo cannot always be interrupted once started)
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="jarvis-dns-probe") as pool:
            fut = pool.submit(socket.getaddrinfo, host, 443, type=socket.SOCK_STREAM)
            try:
                fut.result(timeout=_remaining())
            except FuturesTimeout:
                return self._fail_obs(
                    local_obs,
                    host=host,
                    dns_state="TIMEOUT",
                    transport_state="NOT_TESTED",
                    tls_state="NOT_TESTED",
                    http_state="NOT_TESTED",
                    classification=ConnectivityClassification.DNS_FAILURE,
                    code="DNS_ERROR",
                    msg=f"DNS resolution timed out for {host}.",
                )
            except (socket.gaierror, OSError) as exc:
                return self._fail_obs(
                    local_obs,
                    host=host,
                    dns_state="FAILED",
                    transport_state="NOT_TESTED",
                    tls_state="NOT_TESTED",
                    http_state="NOT_TESTED",
                    classification=ConnectivityClassification.DNS_FAILURE,
                    code="DNS_ERROR",
                    msg=f"DNS resolution failed for {host}: {type(exc).__name__}",
                )

        if _is_cancelled(cancellation_token):
            return self._fail_obs(
                local_obs,
                host=host,
                dns_state="RESOLVED",
                transport_state="CANCELLED",
                tls_state="CANCELLED",
                http_state="CANCELLED",
                classification=ConnectivityClassification.UNKNOWN,
                code="CANCELLED",
                msg="Connectivity probe cancelled after DNS.",
            )

        # Step 2: Strict TLS verified HTTPS HEAD request with remaining monotonic budget
        ctx = ssl.create_default_context()
        url = f"https://{host}/"
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "JARVIS-Lite-Diagnostics/0.3"})
        try:
            with urllib.request.urlopen(req, timeout=_remaining(), context=ctx) as resp:  # noqa: S310
                status = int(getattr(resp, "status", 200))
                return NetworkObservation(
                    observed_at=_utc_now_iso(),
                    interface_availability=local_obs.interface_availability,
                    active_interface_count=local_obs.active_interface_count,
                    has_non_loopback=True,
                    loopback_only=False,
                    local_network_state=local_obs.local_network_state,
                    destination_host=host,
                    dns_state="RESOLVED",
                    transport_state="CONNECTED",
                    tls_state="VERIFIED",
                    http_state=f"HTTP_{status}",
                    connectivity_classification=ConnectivityClassification.INTERNET_REACHABLE_FOR_TESTED_DESTINATION,
                    confidence="HIGH",
                    evidence=local_obs.evidence
                    + (f"DNS resolved and verified TLS HEAD reached {host} (HTTP {status}).",),
                    scope="explicit_probe",
                    probe_executed=True,
                )
        except urllib.error.HTTPError as exc:
            # HTTP 4xx/5xx from destination proves transport + TLS reached destination server
            return NetworkObservation(
                observed_at=_utc_now_iso(),
                interface_availability=local_obs.interface_availability,
                active_interface_count=local_obs.active_interface_count,
                has_non_loopback=True,
                loopback_only=False,
                local_network_state=local_obs.local_network_state,
                destination_host=host,
                dns_state="RESOLVED",
                transport_state="CONNECTED",
                tls_state="VERIFIED",
                http_state=f"HTTP_{int(exc.code)}",
                connectivity_classification=ConnectivityClassification.INTERNET_REACHABLE_FOR_TESTED_DESTINATION,
                confidence="MEDIUM",
                evidence=local_obs.evidence + (f"TLS connection succeeded to {host}; HTTP returned {int(exc.code)}.",),
                scope="explicit_probe",
                probe_executed=True,
            )
        except ssl.SSLError as exc:
            return self._fail_obs(
                local_obs,
                host=host,
                dns_state="RESOLVED",
                transport_state="CONNECTED",
                tls_state="FAILED",
                http_state="FAILED",
                classification=ConnectivityClassification.TLS_FAILURE,
                code="TLS_ERROR",
                msg=f"TLS validation failed for {host}: {type(exc).__name__}",
            )
        except (TimeoutError, socket.timeout):
            return self._fail_obs(
                local_obs,
                host=host,
                dns_state="RESOLVED",
                transport_state="TIMEOUT",
                tls_state="FAILED",
                http_state="FAILED",
                classification=ConnectivityClassification.DESTINATION_UNREACHABLE,
                code="CONNECTION_TIMEOUT",
                msg=f"Connection to {host} timed out.",
            )
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, ssl.SSLError):
                return self._fail_obs(
                    local_obs,
                    host=host,
                    dns_state="RESOLVED",
                    transport_state="CONNECTED",
                    tls_state="FAILED",
                    http_state="FAILED",
                    classification=ConnectivityClassification.TLS_FAILURE,
                    code="TLS_ERROR",
                    msg=f"TLS certificate failure for {host}: {type(reason).__name__}",
                )
            if isinstance(reason, (TimeoutError, socket.timeout)):
                return self._fail_obs(
                    local_obs,
                    host=host,
                    dns_state="RESOLVED",
                    transport_state="TIMEOUT",
                    tls_state="FAILED",
                    http_state="FAILED",
                    classification=ConnectivityClassification.DESTINATION_UNREACHABLE,
                    code="CONNECTION_TIMEOUT",
                    msg=f"Transport timeout reaching {host}.",
                )
            if isinstance(reason, ConnectionRefusedError):
                return self._fail_obs(
                    local_obs,
                    host=host,
                    dns_state="RESOLVED",
                    transport_state="REFUSED",
                    tls_state="NOT_ESTABLISHED",
                    http_state="FAILED",
                    classification=ConnectivityClassification.DESTINATION_UNREACHABLE,
                    code="CONNECTION_REFUSED",
                    msg=f"Connection refused by {host}.",
                )
            return self._fail_obs(
                local_obs,
                host=host,
                dns_state="RESOLVED",
                transport_state="FAILED",
                tls_state="NOT_ESTABLISHED",
                http_state="FAILED",
                classification=ConnectivityClassification.DESTINATION_UNREACHABLE,
                code="DESTINATION_UNREACHABLE",
                msg=f"Could not connect to {host}: {type(reason).__name__ if reason else 'URLError'}",
            )
        except OSError as exc:
            return self._fail_obs(
                local_obs,
                host=host,
                dns_state="RESOLVED",
                transport_state="FAILED",
                tls_state="NOT_ESTABLISHED",
                http_state="FAILED",
                classification=ConnectivityClassification.DESTINATION_UNREACHABLE,
                code="DESTINATION_UNREACHABLE",
                msg=f"Transport failure reaching {host}: {type(exc).__name__}",
            )

    @staticmethod
    def _fail_obs(
        local_obs: NetworkObservation,
        *,
        host: str,
        dns_state: str,
        transport_state: str,
        tls_state: str,
        http_state: str,
        classification: ConnectivityClassification,
        code: str,
        msg: str,
    ) -> NetworkObservation:
        return NetworkObservation(
            observed_at=_utc_now_iso(),
            interface_availability=local_obs.interface_availability,
            active_interface_count=local_obs.active_interface_count,
            has_non_loopback=local_obs.has_non_loopback,
            loopback_only=local_obs.loopback_only,
            local_network_state=local_obs.local_network_state,
            destination_host=host,
            dns_state=dns_state,
            transport_state=transport_state,
            tls_state=tls_state,
            http_state=http_state,
            connectivity_classification=classification,
            confidence="HIGH" if code in {"DNS_ERROR", "TLS_ERROR"} else "MEDIUM",
            evidence=local_obs.evidence + (msg,),
            warnings=("Failure on a single tested host does not prove all internet access is lost.",),
            scope="explicit_probe",
            probe_executed=True,
            error_code=code,
        )
