# Hindi & Hinglish Transcript Normalization Reference (Phase 06, Part 6.4)

## 1. Architecture & Four Representations

Implemented under `jarvis_lite/voice/normalization/` and [`jarvis_lite/voice/transcript_normalizer.py`](../jarvis_lite/voice/transcript_normalizer.py):

1. **Raw transcript (`raw_text`)**: Verbatim output from Whisper (`ggml-tiny.bin` + `whisper-cli.exe`). Never overwritten.
2. **Display transcript (`display_text`)**: Optional `original`, `roman_hindi`, or `bilingual` rendering generated from a reviewed bounded command dictionary (`REVIEWED_DEVANAGARI_DISPLAY_MAP`), leaving unknown names and literal queries in their original script without online translation.
3. **Canonical routing representation (`canonical_command_text`)**: Literal-masked command grammar normalized cleanly for Phase 05 `BrainRouter` alongside `detected_intent_candidates` and `extracted_slots`.
4. **User-corrected transcript (`user_corrected_text`)**: Explicit user edit captured during transcript review, incrementing `revision` and invalidating all earlier proposals and confirmations.

## 2. Unicode & Script Policy

- Devanagari uses NFC normalization preserving combining marks (`Mn`/`Mc`) and punctuation (`।`, `॥`).
- Devanagari digits (`०–९`) normalize to ASCII (`0–9`) cleanly outside protected literals.
- ASCII control bytes and zero-width characters are stripped/flagged deterministically (`TRANSCRIPT_INVALID`).
- Scripts wholly outside Latin and Devanagari are blocked as `TRANSCRIPT_UNSUPPORTED_SCRIPT` rather than executed.

## 3. Numbers, Irregular Hindi (0–100) & Ordinals

- Full explicit `0–100` irregular Hindi vocabulary (Devanagari and Roman Hindi, e.g., `उन्नीस`/`unnis`, `पच्चीस`/`pachees`, `चालीस`/`chalis`, `पचहत्तर`/`pachhattar`, `निन्यानवे`/`ninyanve`, `सौ`/`sau`) plus English number words and Devanagari digits.
- Auxiliary verb `"do"` / `"दो"` (`khol do`, `kar do`, `खोल दो`, `कर दो`) is excluded when preceded by verb stems so it never collides with number `2`.
- Distinguishes absolute (`Volume 40 kar do`) from relative ambiguous adjustments (`Volume 40 aur badhao` -> `TRANSCRIPT_NUMBER_AMBIGUOUS` clarification).
- Reviewed ordinals (`first`/`pehla`/`pehli`/`पहला`/`पहली` .. `fifth`/`paanchvi`/`पाँचवीं`) resolve only when domain or verified session context is present.

## 4. Literal Payload & Negation Protection

- Protected `LiteralSpan` ranges cover quoted payloads, unquoted search queries, GUI typing text (`Notepad mein Hello World likho`), dotted filenames, URLs, and emails.
- Spoken symbol candidates (e.g., `"C plus plus tutorials"` -> `"C++ tutorials"`) are offered as reviewed clarification candidates without silent mutation.
- Negation tokens (`mat`, `nahi`, `मत`, `नहीं`, `rehne do`, `रहने दो`, `do not`, `don't`) are detected strictly outside protected literal spans (`Notepad mein "Chrome mat kholo" likho` preserves the literal string rather than negating typing).
