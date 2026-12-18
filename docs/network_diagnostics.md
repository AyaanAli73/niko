# Network Diagnostics & Privacy Policy (Phase 03, Part 3.5)

## Architecture
- **Local Interface Observations (`network_state.py`)**: Inspects active IPv4/IPv6 interface counts and loopback-vs-external status via `psutil` without collecting or logging MAC addresses, Wi-Fi SSIDs, private IPs, or public IPs.
- **Explicit Connectivity Probes (`connectivity_probe.py`)**: On-demand read-only DNS (`socket.getaddrinfo`) + strict verified TLS HTTPS `HEAD` checks restricted strictly to approved search provider hosts (`SearchProviderRegistry`). Disabled by default unless `[network].allow_external_probes = true` and explicit user authorization is supplied.
- **30-Second Session Cache**: Probe outcomes are cached only in memory per host for `observation_cache_seconds = 30` (never persisted to disk).
- **No Continuous Monitoring**: `[network].continuous_monitoring = false` and `[network].log_network_identifiers = false` are strictly enforced by `config/validator.py`.

## Offline Distinction Rules
- An active local interface never implies proven external internet connectivity (`LOCAL_NETWORK_AVAILABLE`).
- A single timed-out website is never reported as complete internet loss (`TIMEOUT` / `DESTINATION_UNREACHABLE`); `INTERNET_UNAVAILABLE_LIKELY` requires stronger evidence (e.g., `NO_ACTIVE_INTERFACE` or `ERR_INTERNET_DISCONNECTED`).
- Local JARVIS commands (`system.*`, `apps.*`, `windows.*`, `audio.*`, `diagnostics.*`) remain fully operational offline.

## Known Platform Limitation
- Windows OS `socket.getaddrinfo()` calls may not immediately unblock mid-syscall when a Future waiter times out.
