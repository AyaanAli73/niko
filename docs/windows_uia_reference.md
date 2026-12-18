# Windows UI Automation Reference (Phase 08, Part 8.1)

## COM Integration
- Uses installed `comtypes==1.5.0` with `UIAutomationCore.dll` (`IUIAutomation`, `ElementFromHandle`, `ControlViewWalker` default / optional `ContentViewWalker`). Zero new runtime dependencies.

## Traversal Budgets (`[screen.uia]`)
- `max_depth = 5` (hard cap `8`)
- `max_elements = 150` (hard cap `300`)
- `max_children_per_node = 30` (hard cap `60`)
- `max_property_calls = 2000`
- `observation_timeout_seconds = 5` (hard cap `10`)
- `max_response_bytes = 65536` (hard cap `131072`)

## Coordinate Space & Control Types
- `PhysicalBounds` records `left`, `top`, `right`, `bottom`, `width`, `height`, and `coordinate_space = "physical_screen_pixels"`, preserving valid negative secondary-monitor coordinates while rejecting `NaN`, `Inf`, zero-area, or inverted rectangles.
- `control_mapper.py` deterministically maps authoritative UIA ControlType IDs (`50000..50033`) to `CanonicalControlType` (`BUTTON`, `EDIT`, `DOCUMENT`, `CHECK_BOX`, `RADIO_BUTTON`, `LIST`, `WINDOW`, etc.).
