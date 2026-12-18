# Voice Activity Detection Audio Fixtures (`tests/fixtures/audio/`)

- **`fixture_builder.py`**: Deterministic Python stdlib generators (`array('h')`, seeded `random.Random`) covering silence, low noise, transient clicks, clipped bursts, immediate startup activity, internal pauses, and excessive ambient noise at `16000 Hz / mono / int16`.
  - Note: Sine/noise fixtures test acoustic energy, hysteresis, and sample-index boundary preservation — they do **not** simulate real human phonetics or substitute for human speech evaluation.
- **`vad_cases.jsonl`**:
  - Synthetic cases (`syn_01..syn_09`) verify frame splitting, pre-roll, pause preservation, post-roll, uncertainty retention, and impulse rejection deterministically.
  - Representative Phase 06 bilingual prompts (`eval_utt_01..eval_utt_10`) represent the English/Hindi/Hinglish checkpoint command set for Part 6.2/6.3 evaluation. Live microphone recordings require explicit user opt-in consent and are never synthesized or committed to version control.
