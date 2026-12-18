# Browser Observation Architecture (Phase 08, Part 8.2)

## Overview
Part 8.2 adds read-only managed browser DOM observation through `jarvis_lite/vision/browser_view.py` (`BrowserObservationService`) and `jarvis_lite/vision/browser/`, integrated into `ScreenObserverService` (`vision/observer.py`).

## Managed Browser Ownership
- Reuses `BrowserToolService`, `BrowserSessionManager`, and `PlaywrightBrowserBackend`'s single Playwright worker thread (`observe_page_dom` and `check_browser_element_freshness`).
- Never attaches to personal Chrome/Edge instances, never discovers remote debugging ports, and never launches, navigates, or focuses tabs automatically.
- Reuses Phase 03 `BrowserDomService.last_extraction` for verified search-result metadata without duplicating search-result parsers.

## Bounded DOM Extraction (`dom_reader.py`)
- Enforces `max_dom_depth = 8`, `max_visited_nodes = 1500`, `max_elements = 100` (`<=200`), `max_headings = 20`, `max_links = 30`, `max_text_per_region = 300`, `max_total_text_characters = 4000`, `max_response_bytes = 65536`, and `observation_timeout_seconds = 5` inside both JS and Python.
- Reports `ViewportBounds` in `viewport_css_pixels` (never conflated with Windows physical screen pixels).
