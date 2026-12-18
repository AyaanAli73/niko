# Part 8.2 Controlled Browser Observation Fixtures

- `index.html`: Local loopback fixture containing English & Hindi headings, named semantic button (`data-testid="btn-save-draft"`), duplicate `"Save"` buttons, disabled button, search input, password canary (`SYNTHETIC_PWD_CANARY_802`), hidden token canary (`SYNTHETIC_HIDDEN_TOKEN_802`), contenteditable canary (`SYNTHETIC_PRIVATE_EDITABLE_802`), checkbox, select, link, CSS-hidden & offscreen controls, untrusted prompt-injection label, and `window.__replaceDynamicButton()` for DOM replacement staleness tests.
- `secondary.html`: Secondary loopback page for navigation invalidation tests.
