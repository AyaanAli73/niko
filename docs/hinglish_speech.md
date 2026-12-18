# Hindi, Hinglish & Code-Switching Speech Strategy (Phase 07, Part 7.2)

## 1. Controlled Roman Hindi Conversion (`config/pronunciation/roman_hindi.json`)
- Applies phrase-longest-match before word rules (`nahi khul paya -> नहीं खुल पाया`, `khul gaya hai -> खुल गया है`, `kar diya hai -> कर दिया है`, `tayyar hoon -> तैयार हूँ`, `dobara batayein -> दोबारा बताइए`).
- Supports reviewed spelling variants (`nahi/nahin`, `hoon/hun`, `chalis/chaalis`, `kholo/khol do`).
- Protects ambiguous tokens (`"main"` converts to `"मैं"` only in Hindi clauses without English technical lookahead like `"main function"`; quoted personal names stay unmodified; unknown English words stay English).

## 2. Four Code-Switching Strategies (`[voice.tts.code_switching]`)
- **Strategy A — `hindi_dominant` (default)**: Normalizes Hinglish clauses into Devanagari + Hindi brand pronunciations (`"Sir, Chrome khul gaya hai." -> "सर, क्रोम खुल गया है."`) using verified `hm_omega` (`hi-in`). Prevents unnatural speaker jitter.
- **Strategy B — `english_dominant`**: Keeps English frontend (`bm_george` / `en-gb`/`en-us`) cleanly without pretending an English SAPI/Kokoro voice handles arbitrary Devanagari.
- **Strategy C — `mixed_phonemes` (experimental)**: Gated behind `allow_experimental_mixed_phonemes = true`; disabled by default (`false`) pending formal listening evaluation.
- **Strategy D — `segmented`**: Splits only at punctuation/clause boundaries (`<= max_segments`), merges adjacent same-language spans, synthesizes sequentially (`bm_george` for English clauses, `hm_omega` for Hindi clauses), and inserts bounded zero-amplitude silence (`segment_pause_ms = 120 ms`). Separate EN/HI voices are never represented as the same speaker.

## 3. Phoneme Verification Against Kokoro 115-Token Vocabulary
- `DualFrontendPhonemizer` normalizes Hindi danda (`।`/`॥` -> `.`) for sentence pauses and validates every symbol against installed `tokenizer.json` (`vocab_size = 115`).
- Unknown phonemes raise explicit `TTS_UNKNOWN_PHONEME`; requests exceeding `max_context_tokens = 510` raise `TTS_CONTEXT_LIMIT_EXCEEDED` without silent truncation or deletion.
- Windows SAPI fallback receives plain normalized text (`SpeechSegment.normalized_text`), never Kokoro IPA strings, and refuses speaking Hindi via US English SAPI tokens (`TTS_HINDI_SAPI_UNAVAILABLE`).
