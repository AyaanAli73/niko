# Phase 08 — Part 8.1: Native Windows UI Automation Tree & Observation

## Status
- **Implementation**: Complete (`[screen].enabled = false` by default, `observation_only = true`, zero new dependencies using `comtypes==1.5.0` + `UIAutomationCore.dll`).
- **Core Modules**: `jarvis_lite/vision/{models,errors,privacy_policy,observation_store,reference_registry,uia,observer,diagnostics,tool_handlers}.py` and `jarvis_lite/vision/windows/{com_worker,uia_backend,foreground_resolver,tree_walker,control_mapper,bounds_validator}.py`.
- **Tools & Commands**: Registered 6 read-only `vision.*` tools (`vision.status`, `vision.inspect_active_window`, `vision.list_controls`, `vision.inspect_control`, `vision.refresh_observation`, `vision.clear_observation_context`), CLI commands (`Screen status`, `Inspect active window`, `List visible controls`, `Inspect control E003`, `Refresh screen observation`, `Clear screen observation`), and `doctor` `screen_observation`.

## Observed Verification & Benchmark Results
- `inspect_uia`: `uia_available = true` (`comtypes 1.5.0 + UIAutomationCore.dll ready.`), `observation_only = true`, `exclude_password_fields = true`.
- `uia_smoke_test --synthetic --fixture-window`: `synthetic` (`retained = 3`, `redacted = 1`, `canary_leaked = false`); `fixture_window` (`PENDING_FOREGROUND` on non-interactive host; live foreground Notepad/fixture verification requires interactive desktop foregrounding).
- `benchmark_uia --synthetic`: `51` nodes `median = 0.7 ms`, `p95 = 0.938 ms`, `serialized_bytes = 23009` (`<= 64 KiB`), `baseline_rss = 34.95 MB`, `after_rss = 40.44 MB`.
