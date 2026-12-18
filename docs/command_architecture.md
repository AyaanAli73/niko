# JARVIS Lite Command Processing Architecture

## Request Lifecycle
1. **Input Validation & Normalization** (`jarvis_lite/commands/normalizer.py`): Enforces max length (4096), rejects control chars/unbalanced quotes, applies Unicode NFKC, strips assistant prefix only when followed by a command, and preserves Windows backslashes and quoted text.
2. **Parsing** (`jarvis_lite/commands/parser.py`): Tokenizes without POSIX backslash mangling, detects negated instructions (`is_negated`) and compound commands (`is_compound`), matches longest registered alias, and extracts `--flags` + positional arguments.
3. **Routing** (`jarvis_lite/commands/router.py`): Resolves canonical IDs/aliases via `CommandRegistry`, distinguishes `AVAILABLE` vs `NOT_IMPLEMENTED` capabilities, and uses `difflib` for non-executing suggestions on unknown commands.
4. **Validation** (`jarvis_lite/commands/validator.py`): Enforces availability, flag allowlists, argument counts, risk boundaries, and interactive-only checks before handler invocation.
5. **Execution** (`jarvis_lite/commands/executor.py`): Measures duration, respects `threading.Event` cancellation, isolates handler exceptions, and logs metadata without raw user command text.
6. **Presentation** (`jarvis_lite/interface/`): Formats responses for interactive terminal or strict `--json` output, completely decoupled from command business logic so future GUI/voice layers reuse `CommandService` directly.
