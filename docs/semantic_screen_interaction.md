# Semantic Screen Interaction (Phase 08, Part 8.4)

## Execution Backends
- **Native UIA (`invoke_uia_control`)**: Runs on `UiaComWorker`, re-locates the exact control in the approved HWND, checks `IsEnabled`/`IsOffscreen`, refreshes `CurrentBoundingRectangle`, and invokes `InvokePattern.Invoke()`.
- **Managed Browser DOM (`click_browser_element_live`)**: Runs on `PlaywrightBrowserBackend._run_on_worker`, revalidates `match_count == 1` and WeakMap node identity (`expected_weakmap_token`), and calls `locator.click(force=False)`.
- **Restricted Physical Mouse**: Verifies `WindowFromPoint` belongs to the approved HWND, acquires single desktop-input ownership (`_input_lock`), and submits one click via `MouseController` (`max_mutation_retries = 0`).

## Window Movement & Postconditions
- Moving a window triggers fresh foreground, identity, and geometry validation before dispatch; obsolete coordinates are never blindly reused.
- Post-action verification distinguishes `DRY_RUN_COMPLETED`, `VERIFIED`, and `UNVERIFIED` (`INPUT_SUBMITTED`).
