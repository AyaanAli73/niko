# Speech Text Normalization Reference (Phase 07, Part 7.2)

## 1. Distinct Text Representations
JARVIS Lite keeps speech preparation strictly separate from terminal/GUI display and tool execution:
1. **Original text**: Exact verified assistant response (preserved untouched in `SpeechNormalizationResult.original_text` and `SpeechPlan.original_text`).
2. **Display text**: Exact text rendered to the user (`display_text == original_text`).
3. **Speech-ready text**: Normalized Hindi/English/Hinglish wording prepared for pronunciation (`speech_ready_text`), with every transformation recorded cleanly via `TransformationEdit(rule_id, stage, source_span, source_text, replacement_text)`.
4. **Phoneme representation**: Verified eSpeak NG IPA sequence passed through `apply_reviewed_phoneme_compatibility`.
5. **Token representation**: Exact pinned boundary-padded token IDs `[0, ..., 0]` validated against `tokenizer.json` (`vocab_size = 115`, `max_context_tokens = 510`).

## 2. Protected Spans & Privacy Redaction
Before expansion, deterministic longest-match precedence guards scan and mask:
- **Sensitive credentials** (`password=...`, API keys `sk-...`, Bearer tokens, OTP/PIN codes, Aadhaar-like spaced identifiers): redacted from speech (`"redacted sensitive value"` / `"संवेदनशील जानकारी छुपाई गई है"`) while keeping `display_text` untouched (`preserve_sensitive_values = false`).
- **URLs, Emails, Windows Paths, Backticked Code**: summarized cleanly (`"link to <domain>"`, `"email address"`, `"file path"`) unless `allow_read_verbatim_protected` metadata is explicitly authorized.
- **Software Versions, IPv4, Filenames, Symbols, Quotes**:
  - Software versions (`3.14.4` -> `"three point fourteen point four"`)
  - IPv4 (`192.168.1.1` -> `"one nine two dot one six eight dot one dot one"`)
  - Filenames (`Report_2026.pdf` -> `"Report 2026 dot P D F"`, preventing `2026` calendar parsing)
  - Punctuation-sensitive tokens (`C++`, `C#`, `.NET`) and quoted literals/names (`"Aarav Sharma"`).

## 3. Numbers, Units, Currencies, Dates & Times
- **English numbers** (`english_numbers.py`): Exact `Decimal`/lexical formatting (`british` `"one hundred and five"` vs `american` `"one hundred five"`, `indian` vs `international` grouping, exact decimal digits `"0.05"` -> `"zero point zero five"`, ordinals, percentages, leading-zero codes `"007"`).
- **Hindi numbers** (`hindi_numbers.py`): Full explicit `0..100` Devanagari lookup (`HINDI_0_TO_100`, handling irregulars `उन्नीस`, `उनतीस`, `उनचास`, `पचहत्तर`, `नवासी`, `निन्यानवे`), Indian grouping (`हज़ार`, `लाख`, `करोड़`, `अरब`), Devanagari digits (`०-९`), decimal `दशमलव`, negative `माइनस`, percent `प्रतिशत`.
- **Units** (`unit_currency_datetime.py`): `KB`, `MB`/`Mb`, `GB`, `MiB`/`KiB`/`GiB`, `Mbps`/`Kbps`/`Gbps`, `Hz`/`MHz`/`GHz`, `ms`, `seconds`, `°C`/`°F`, `%` — no silent unit conversions.
- **Currency**: `₹` (`rupees`/`paise`, `रुपये`/`पैसे`) and `$` (`dollars`/`cents`) without currency exchange conversions.
- **Dates & Times**: `12:00 AM`/`12:00 PM` distinct; ambiguous slash dates (`03/04/2026`) stay literal unless `ResponseStatusMetadata.date_format_hint` is supplied (`"dmy"` or `"mdy"`).
