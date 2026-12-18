# Offline Scoped File Search Fixtures (Phase 04, Part 4.1)

Controlled synthetic filesystem builders for testing Phase 04 Part 4.1 without touching real personal `Desktop`, `Documents`, or `Downloads` folders.

- `fixture_builder.py` constructs isolated directory hierarchies inside `tmp_path`, including:
  - Approved roots (`Desktop`, `Documents`, `Downloads`) plus an unapproved sibling directory (`Downloads_Outside`) for prefix-escape checks.
  - Sample metadata-only dummy files (`.pdf`, `.py`, `.txt`, `.png`, Unicode/Hindi filenames) with controlled sizes and modification timestamps.
  - Deep nested folders (exceeding `default_max_depth=4` and `hard_max_depth=8`) for bounded traversal verification.
  - Protected-name subdirectories (`.ssh`, `.git`, `AppData`) inside a root to verify scanner exclusion.
