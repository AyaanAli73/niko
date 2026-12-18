# Browser Observation Privacy & Untrusted Content Isolation (Phase 08, Part 8.2)

## Protected Schemes & Fields
- `url_sanitizer.py` blocks `chrome://`, `edge://`, `about:`, `chrome-extension://`, `devtools://`, `file://`, `javascript:`, and `data:` URLs, and strips userinfo, query values, and fragments from sanitized URLs.
- `sensitive_classifier.py` and `BOUNDED_DOM_EXTRACT_JS` exclude `input[type=password]`, `input[type=hidden]`, `autocomplete` credential/OTP/credit-card fields, `contenteditable`, and `textarea` before collecting labels or text, and never read `.value`, cookies, `localStorage`, `sessionStorage`, or `IndexedDB`.

## Untrusted Webpage Content
- All webpage titles, headings, and labels are treated strictly as untrusted data (`allow_model_direct_observation = false`, `enable_semantic_clicking = false`, `allow_arbitrary_javascript = false`).
