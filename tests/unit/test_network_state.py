"""Unit tests for privacy-safe interface observations and authorized connectivity probes."""

from __future__ import annotations

import socket
import ssl
import threading
from types import SimpleNamespace

import pytest

from jarvis_lite.tools.browser_control.reliability.connectivity_probe import (
    NetworkDiagnosticsService,
)
from jarvis_lite.tools.browser_control.reliability.models import (
    ConnectivityClassification,
)
from jarvis_lite.tools.browser_control.reliability.network_state import inspect_local_interfaces


def _up_stats(*names: str):
    return {n: SimpleNamespace(isup=True) for n in names}


def _addr(fam, addr: str):
    return SimpleNamespace(family=fam, address=addr)


@pytest.mark.unit
def test_local_interface_classifications_and_privacy() -> None:
    # 1. No active interfaces
    obs0 = inspect_local_interfaces(stats_fn=lambda: {}, addrs_fn=lambda: {})
    assert obs0.connectivity_classification == ConnectivityClassification.NO_ACTIVE_INTERFACE
    assert obs0.has_non_loopback is False

    # 2. Loopback-only interface
    obs_lo = inspect_local_interfaces(
        stats_fn=lambda: _up_stats("Loopback Pseudo-Interface 1"),
        addrs_fn=lambda: {"Loopback Pseudo-Interface 1": [_addr(socket.AF_INET, "127.0.0.1")]},
    )
    assert obs_lo.loopback_only is True
    assert obs_lo.connectivity_classification == ConnectivityClassification.NO_ACTIVE_INTERFACE

    # 3. Non-loopback interface up does NOT falsely claim internet reachable & never leaks raw IPs
    obs_lan = inspect_local_interfaces(
        stats_fn=lambda: _up_stats("Wi-Fi"),
        addrs_fn=lambda: {"Wi-Fi": [_addr(socket.AF_INET, "192.168.1.42")]},
    )
    assert obs_lan.has_non_loopback is True
    assert obs_lan.connectivity_classification == ConnectivityClassification.LOCAL_NETWORK_AVAILABLE
    assert "192.168.1.42" not in str(obs_lan.to_dict())

    # 4. OS metadata unavailable handled gracefully
    def _boom():
        raise OSError("ifaces unavailable")

    obs_err = inspect_local_interfaces(stats_fn=_boom, addrs_fn=_boom)
    assert obs_err.connectivity_classification == ConnectivityClassification.UNKNOWN


@pytest.mark.unit
def test_connectivity_probe_authorization_cache_cancellation_and_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    lan_obs = inspect_local_interfaces(
        stats_fn=lambda: _up_stats("Ethernet"),
        addrs_fn=lambda: {"Ethernet": [_addr(socket.AF_INET, "10.0.0.5")]},
    )
    clock_val = [100.0]
    svc = NetworkDiagnosticsService(
        interface_inspector=lambda: lan_obs,
        clock_fn=lambda: clock_val[0],
    )

    # 1. Policy disables probes -> skipped cleanly without touching network
    unauth = svc.diagnose_destination(provider="google", allow_external_probes=False, authorized=True)
    assert unauth.probe_executed is False

    # 2. Allowed by policy but missing user authorization -> PERMISSION_DENIED
    unauth2 = svc.diagnose_destination(provider="google", allow_external_probes=True, authorized=False)
    assert unauth2.error_code == "PERMISSION_DENIED"
    assert unauth2.probe_executed is False

    # 3. Invalid arbitrary provider rejected
    bad_p = svc.diagnose_destination(provider="evil-scanner.local", allow_external_probes=True, authorized=True)
    assert bad_p.error_code == "INVALID_ARGUMENT"

    # 4. Cancellation before probe
    ev = threading.Event()
    ev.set()
    c_obs = svc.diagnose_destination(provider="google", allow_external_probes=True, authorized=True, cancellation_token=ev)
    assert c_obs.error_code == "CANCELLED"
    assert c_obs.probe_executed is False

    # 5. DNS failure
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_kw: (_ for _ in ()).throw(socket.gaierror("fail")))
    dns_fail = svc.diagnose_destination(provider="google", allow_external_probes=True, authorized=True, cache_seconds=0)
    assert dns_fail.error_code == "DNS_ERROR"
    assert dns_fail.connectivity_classification == ConnectivityClassification.DNS_FAILURE

    # 6. DNS succeeds -> TLS certificate failure (never downgraded)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))])
    import urllib.request

    def _tls_fail(*_a, **_kw):
        raise urllib.error.URLError(ssl.SSLCertVerificationError("expired"))

    monkeypatch.setattr(urllib.request, "urlopen", _tls_fail)
    tls_res = svc.diagnose_destination(provider="google", allow_external_probes=True, authorized=True, cache_seconds=0)
    assert tls_res.error_code == "TLS_ERROR"
    assert tls_res.connectivity_classification == ConnectivityClassification.TLS_FAILURE

    # 7. Connection refused vs successful response + 30s cache expiry
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *_a, **_kw: (_ for _ in ()).throw(urllib.error.URLError(ConnectionRefusedError("refused"))),
    )
    ref_res = svc.diagnose_destination(provider="youtube", allow_external_probes=True, authorized=True, cache_seconds=0)
    assert ref_res.error_code == "CONNECTION_REFUSED"

    class _FakeResp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return None

    probe_calls = [0]

    def _ok_head(*_a, **_kw):
        probe_calls[0] += 1
        return _FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", _ok_head)
    ok1 = svc.diagnose_destination(provider="google", allow_external_probes=True, authorized=True, cache_seconds=30)
    assert ok1.connectivity_classification == ConnectivityClassification.INTERNET_REACHABLE_FOR_TESTED_DESTINATION
    assert ok1.probe_executed is True

    # Within 30s returns cached observation without duplicate network call
    clock_val[0] += 10.0
    ok2 = svc.diagnose_destination(provider="google", allow_external_probes=True, authorized=True, cache_seconds=30)
    assert ok2.cached is True and probe_calls[0] == 1

    # Past 30s performs fresh probe
    clock_val[0] += 35.0
    ok3 = svc.diagnose_destination(provider="google", allow_external_probes=True, authorized=True, cache_seconds=30)
    assert ok3.cached is False and probe_calls[0] == 2
