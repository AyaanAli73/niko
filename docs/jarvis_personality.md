# JARVIS Personality & Conversational Management (Phase 07, Part 7.3)

## 1. Built-in Personalities (`config/personalities.json`)
- **`classic_jarvis`** (default): Calm, polished, respectful, concise, confident when verified evidence exists (`default_addressing_style = "sir"`).
- **`friendly`**: Relaxed, conversational English, Hindi, and Hinglish without unnecessary honorifics.
- **`professional`**: Formal, clear, task-focused reporting with minimal casual phrasing.
- **`minimal`**: Terse direct status statements (`concise`, no greetings or variation) for minimum speech duration.

## 2. Addressing Styles & Verbosity
- Supported addressing styles: `sir`, `maam`, `name`, `none`, `custom` (`custom_address <= 40` plain-text characters, zero control/SSML characters).
- Never infers gender or title from voice input; custom names require explicit user configuration.
- Verbosity modes: `concise`, `balanced` (default), `detailed`. Brevity never strips negation, uncertainty, confirmation prompts, partial counts, or privacy warnings.

## 3. Bounded Response Variation & Session Rules
- `ResponseVariationSelector` avoids repeating identical wording consecutively using a bounded session ring buffer (`recent_template_history = 5`, max `20`), with deterministic index selection for automated tests.
- Startup greetings remain disabled by default (`[personality.interaction].startup_greeting = false`) and use configured local time without claiming emotions or consciousness.
