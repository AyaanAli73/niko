# Screen Observation Architecture (Phase 08, Part 8.1)

## Overview
Part 8.1 introduces strictly read-only native Microsoft Windows UI Automation (UIA) foreground-window observation through `jarvis_lite/vision/` (`WindowsUiaService` in `uia.py` and `ScreenObserverService` in `observer.py`).

## Pipeline
`Explicit Request -> Permission & Config Admission -> ForegroundTargetResolver (Phase 02 WindowDiscoveryService) -> Protected Window Filter -> UiaComWorker (Dedicated COM MTA Thread) -> ElementFromHandle + ControlViewWalker -> Two-Stage Privacy Traversal -> PhysicalBounds Validation -> SessionObservationStore & ElementReferenceRegistry -> Sanitized WindowObservation`

## Key Boundaries
- **Observation-Only**: No UIA pattern mutation (`Invoke`, `SetValue`), no `SendInput`, no automatic focus changes, and no semantic clicking (reserved for Part 8.4).
- **COM Apartment Isolation**: `UiaComWorker` initializes `COINIT_MULTITHREADED` once on `jarvis-uia-com-worker` and returns immutable serialized `WindowObservation` dataclasses.
- **Session-Bound References**: Opaque references (`E001`..) expire after `observation_ttl_seconds = 15` and invalidate on session change, foreground HWND/PID change, or window movement/resize.
