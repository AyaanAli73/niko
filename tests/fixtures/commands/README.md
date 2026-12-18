# Bilingual & Multilingual Command Evaluation Corpus (`corpus.jsonl`)

Synthetic, harmless desktop command evaluation fixture for **Phase 05, Part 5.1 (Rule-Based Fast Command Router)** and **Part 5.5 (Offline AI Evaluation)**.

- **Total records**: >= 210 manually reviewed test cases covering:
  - English (`en`), Hindi Devanagari (`hi`), and Romanized Hinglish (`hinglish`)
  - Applications, Windows, Audio & Display, Browser Navigation & Search, Media & Tabs, Scoped File Search, File Creation & Rename, Plain-Text Editing, Unicode GUI Typing, Document & PDF Operations, Reviewed Workflows, System/Session/Emergency Stop
  - Security & edge categories: Negation (`NEGATED`), Ambiguous targets (`CLARIFICATION_REQUIRED`), Numeric range/malformed checks (`INVALID_ARGUMENT`), Malformed quotes (`UNBALANCED_QUOTES`), Unsupported compound chains (`COMPOUND_COMMAND_UNSUPPORTED`), Literal command-looking payloads (`MATCHED`), Unknown JSON tool requests (`TOOL_NOT_FOUND`), Feature-disabled PDF extraction (`FEATURE_UNAVAILABLE`), Conversational questions (`FALLBACK_REQUIRED`).
- **Splits**:
  - `split="curated"`: Primary reviewed grammar cases.
  - `split="heldout"`: Held-out paraphrase generalization subset (intentionally kept honest without bespoke rules).
- No personal paths, secrets, or user history entries appear in this file.
