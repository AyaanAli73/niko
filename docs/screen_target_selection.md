# Screen Target Selection (Phase 08, Part 8.4)

## Overview
`jarvis_lite/vision/targeting/` implements deterministic, evidence-based target selection across Part 8.1 (UIA), Part 8.2 (managed browser DOM), and Part 8.3 (OCR visual observations).

## Ranking Tiers
1. **Tier 1 (`100` / `95`)**: Exact session reference (`E001`, `B001`) or verified unique semantic identifier (`automation_id` / `data-testid`).
2. **Tier 2 (`85` / `82`)**: Exact label and role match within the approved scope.
3. **Tier 3 (`75`)**: Reviewed multilingual alias (`save`/`सहेजें`, `settings`/`सेटिंग्स`, `search`/`खोजें`, etc.) without conflating distinct operations (`Save` vs `Save As`).
4. **Tier 4 (`50`)**: Partial/fuzzy suggestion (`allow_fuzzy_execution = false`).
5. **Tier 5 (`35`)**: OCR-assisted label candidate (`allow_ocr_only_execution = false`).

## Ambiguity & References
- Multiple eligible matches trigger `CLARIFICATION_REQUIRED` with an immutable `ClarificationSnapshot` (`<= 5` candidates).
- Selected targets receive session-bound `T001..` references capped by `min(selection_ttl_seconds=15, source_ttl)`.
