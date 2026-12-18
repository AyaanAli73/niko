# JARVIS Lite — Hybrid Intelligence & Fast Command Router Architecture

## Overview

Phase 05 Part 5.1 introduces `jarvis_lite/brain/` as the deterministic fast path of JARVIS Lite's hybrid intelligence architecture. All clear English, Hindi Devanagari, and Romanized Hinglish instructions are resolved locally in sub-millisecond time without loading any local LLM or external API.

## Processing Pipeline

1. **Input Validation & Literal Masking (`brain/normalizer.py`, `brain/literal_parser.py`)**:
   - Preserves `original_text` immutably.
   - Masks balanced single (`'...'`, `‘...’`) and double (`"..."`, `“...”`) quoted spans with character offsets before normalization.
   - Rejects unbalanced quotes (`UNBALANCED_QUOTES`), excessive lengths, and unquoted control characters while keeping literal newlines/casing/paths/punctuation inside quotes intact.
2. **Literal-Aware Tokenization (`brain/tokenizer.py`)**:
   - Records `TokenSpan(raw_value, normalized_value, start_offset, end_offset, token_kind)` across `COMMAND_WORD`, `ALIAS`, `NUMBER`, `QUOTED_LITERAL`, `URL`, `PATH`, `PUNCTUATION`, and `UNCLASSIFIED`.
3. **Grammar Normalization (`brain/normalizer.py`)**:
   - Strips optional leading assistant prefixes (`jarvis`, `hey jarvis`, `hello jarvis`, `जार्विस`) and positional boundary politeness markers (`please`, `kindly`, `zara`, `bhai`, `भाई`) strictly outside quoted literals.
4. **Safety Classification (`brain/negation.py`)**:
   - Inspects unquoted command grammar only for negation (`don't`, `do not`, `never`, `mat`, `nahi`, `मत`, `नहीं`), conflicting corrections, and unsupported multi-action chains (`and`/`aur` linking distinct verbs).
5. **Ambiguity & Slot Checks (`brain/ambiguity.py`, `brain/clarification.py`)**:
   - Blocks vague targets (`Open that thing`, `Woh kholo`, `File open karo`) with structured `ClarificationRequest` objects instead of guessing.
6. **Deterministic Rule Selection & Proposal Validation (`brain/rule_matcher.py`, `brain/validation.py`)**:
   - Evaluates registered rules in priority/specificity order, parses Unicode/word numerics & ordinals (`brain/number_parser.py`), resolves verified aliases (`brain/aliases.py` reusing `ApplicationRegistry`), and validates every `ToolProposal` independently against `ToolRegistry` & `validate_tool_request` before returning `RoutingDecision` (`executed=False`).
7. **Execution Isolation (`commands/service.py`)**:
   - `BrainRouter.route()` never executes side effects.
   - `CommandService.execute_decision()` routes eligible proposals strictly through `ToolExecutor` (`ToolRequest` -> permissions -> confirmation -> cancellation -> `ActionResult`).
8. **Future Local Model Fallback (`brain/fallback.py`)**:
   - `PlannerProvider` interface stays backed by `NullPlannerProvider` (`NOT_IMPLEMENTED`, `enabled = false`) until Part 5.2 (`llama.cpp` + `Qwen2.5-0.5B-Instruct`).
