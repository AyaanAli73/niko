# Niko Command Processing Architecture

## Request Lifecycle
1. **Input Validation & Normalization** (`niko/commands/normalizer.py`): Enforces max length (4096), rejects control chars/unbalanced quotes, applies Unicode NFKC, strips assistant prefix only when followed by a command, and preserves Windows backslashes and quoted text.
2. **Parsing** (`niko/commands/parser.py`): Tokenizes without POSIX backslash mangling, detects negated instructions (`is_negated`) and compound commands (`is_compound`), matches longest registered alias, and extracts `--flags` + positional arguments.
3. **Routing** (`niko/commands/router.py`): Resolves canonical IDs/aliases via `CommandRegistry`, distinguishes `AVAILABLE` vs `NOT_IMPLEMENTED` capabilities, and uses `difflib` for non-executing suggestions on unknown commands.
4. **Validation** (`niko/commands/validator.py`): Enforces availability, flag allowlists, argument counts, risk boundaries, and interactive-only checks before handler invocation.
5. **Execution** (`niko/commands/executor.py`): Measures duration, respects `threading.Event` cancellation, isolates handler exceptions, and logs metadata without raw user command text.
6. **Presentation** (`niko/interface/`): Formats responses for interactive terminal or strict `--json` output, completely decoupled from command business logic so future GUI/voice layers reuse `CommandService` directly.
