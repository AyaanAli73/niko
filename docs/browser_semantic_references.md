# Browser Semantic Locators & References (Phase 08, Part 8.2)

## Semantic Locator Descriptors (`semantic_locator.py`)
- `SemanticLocatorDescriptor` prioritizes `test_id` (`get_by_test_id`), `dom_id`, and `role_name` (`get_by_role(..., exact=True)`) without ever accepting model-supplied CSS selectors, XPath, or arbitrary JavaScript.
- Duplicate controls sharing the same `(role, safe_name)` without a unique identifier are flagged `ambiguous = True` (`REFERENCE_AMBIGUOUS`) rather than silently selecting `first` / `nth(0)`.

## Session-Bound References (`reference_store.py`)
- Issues opaque `B001..` references bound to `session_id`, `managed_browser_session_id`, `page_id`, `navigation_generation`, `document_identity`, `dom_node_token` (via read-only `WeakMap`), and `observation_ttl_seconds = 15`.
- Live revalidation (`inspect_element`) detects cross-session access, TTL expiry (`REFERENCE_EXPIRED`), tab/navigation changes (`TARGET_CHANGED`), dynamic DOM node replacement (`TARGET_CHANGED`), and ambiguity (`REFERENCE_AMBIGUOUS`).
