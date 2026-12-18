# JARVIS Lite Foundation Performance Baseline

## Test Environment
- **Runtime**: Python 3.14.4 (64-bit, `.venv`)
- **Platform**: Windows 11 AMD64
- **Detected Profile**: `enhanced`
- **Scenario**: `idle-desktop` (`--standard --iterations 5`, 20 lightweight samples)

## Measured Observations vs Provisional Targets
| Metric | Measured Value | Provisional Target | Notes |
|---|---|---|---|
| In-process startup (`initialize()`) | `3449.97 ms` | `<= 2000 ms` | Exceeds target due to live PowerShell CIM queries during `profile = "auto"` resolution |
| One-shot subprocess (`--command version --json`) | `3202.76 ms` | — | Includes Python + startup |
| Idle RSS | `35.8 MiB` | `<= 150 MiB` | Well under target |
| Peak / Post-sequence RSS (20 cmds) | `35.82 / 35.82 MiB` | Stable | `+0.02 MiB` delta; `1` active thread, `1` log handler |
| Idle CPU (`0.2s` window) | `0.0%` | Near `0%` | Unnormalized psutil process CPU |
| Lightweight command latency (mean / p95) | `0.35 ms / 0.7 ms` | `<= 250 ms / 500 ms` | `help`, `version`, `ram`, `profile` |
| Diagnostic commands (`status` / `resources` / `doctor`) | `2841.53 / 51.98 / 2822.53 ms` | — | `status` & `doctor` run `ConfigurationManager.load()` with PowerShell CIM probes |
| Shutdown cleanup | `0.31 ms` | — | Clean handler flush/close |

## Storage Footprint (Measured)
- `jarvis_lite/`: `0.34 MiB`
- `diagnostics/`: `0.13 MiB`
- `tests/`: `0.22 MiB`
- `docs/`: `0.02 MiB`
- `.venv/`: `53.06 MiB`
- `data/diagnostics/`: `0.02 MiB`
- `logs/`: `0.03 MiB`
- `models/`: `0.0 MiB`

## Limitations & Recommendations
- `psutil` process CPU is unnormalized across logical processors.
- Caching or deferring PowerShell CIM queries when a recent validated hardware report exists is a straightforward future optimization if faster startup is desired.
